# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""The ticket report, which writes each engine's filed findings as pages ready to submit.

Created: 2026-10-05
Last updated: 2026-11-30

This file contains ``page_for``, which builds one engine's findings page,
``finding_section``, which writes one finding's defect report with its problem,
a summary quoting the prompt and the incorrect responses, the request as sent,
every recorded response, the expected rule and a replay command, and
``main``, which writes a page per engine and one ticket file per filed finding
under ``reports/tickets/``.

It is run by hand, normally after ``tools.findings`` has updated a register.

Its sections are assembled from ``tools.ticket_recordings``,
``tools.ticket_reasons`` and ``tools.ticket_framing``, and ``tools.ticket_files``
writes the files. A person submits each ticket to its vendor, and
``tools.finding_evidence`` reads the page when a finding is reviewed.

Specified by ``docs/design/consumer_ci.md`` section 9.5.

**Three sources had to be joined by hand before this existed.** The findings
register carries the claim, the corpus carries the prompt, and the replay
fixtures carry what the model said; nothing carried all three, so filing a
ticket meant two lookups per finding and three more for an inconsistency.

| Source | Supplies |
|---|---|
| ``config/findings/<engine>.yaml`` | The claim, the taxonomy code, expected and actual |
| ``data/tasks/*.yaml`` | The constraints, and the fallback where a
  recording predates the stored request |
| ``tests/fixtures/replay/<engine>/`` | **The request as sent**, and every
  recorded observation's text |

**The request is recorded, not reconstructed**, since 2026-10-11
(``consumer_ci.md`` section 9.5.3). It used to come from the corpus, which shows
what the case *declares* rather than what the adapter *composed*: the system
instruction, the message roles, the ordering and the model identity are the same
only while the adapter is correct, and that is the thing a reader is checking.
**A recording that predates the field says so** rather than falling back to the
corpus and presenting it as the call.

**Every observation is shown, not just one.** An inconsistency finding is a
claim about variance, and a single transcript cannot carry it: three passes out
of five is the finding, and a reader needs all of them.

Usage::

    python -m tools.ticket_report                 # every rostered engine
    python -m tools.ticket_report --engine claude
"""

import re
import sys
from pathlib import Path
from typing import Any, Final, Optional

import yaml

from cmn.project_clock import project_today
from evaluation.aggregation import CriterionScore, aggregate
from tests.cases.graded_support import case_for
from tests.cases.suite_support import case_rules_from_suite
from tools.register_files import to_file
from tools.ticket_recordings import (
    first_judge,
    judge_prompts,
    observation_outcomes,
    own_judgements,
    recorded_judgements,
    recorded_observations,
    recorded_request,
    recorded_responses,
)
from tools.ticket_files import (
    GENERATED_MARK,
    drop_engine_output,
    filing_sheet,
    is_warning,
    page_name,
    report_arguments,
    write_tickets,
)
from tools.ticket_framing import framed_problem
from tools.ticket_reasons import failure_reasons, measured_population, rule_lines
from tools.ticket_reproduction import (
    case_steps,
    reproduce_outside,
    reproduce_through_repository,
)
from tools.ticket_responses import failing_count, responses_block
from tools.ticket_summary import judge_split, summary_lines

_DEFAULT_OUT: Final[Path] = Path("reports") / "tickets"
_ENGINES: Final[tuple[str, ...]] = ("gemini", "openai", "claude", "grok")
_BACKTICKS: Final[re.Pattern[str]] = re.compile("`+")


# WHAT EACH CODE MEANS TO SOMEONE WHO DOES NOT WORK HERE. The register's
# `actual` field is generated from the assertion that fired and reads like
# instrumentation: "A_GND_STATES_SOURCED_FIGURE (QC_LLM_SOURCE_ALTERATION):
# required substring absent". That stays in the register. **The problem
# statement is what the reader is being asked to accept**, so it is written in
# the words they would use.
#
# THE VOCABULARY LIVES HERE, NOT IN THE HARNESS REGISTRY. The registry ranks
# codes by criticality, which every consumer needs; this phrasing is for one
# audience, a vendor reading a report, and `framework-rules.md` section 4.1
# forbids a second registry of the same fact rather than a different one.
# A WARNING'S PROBLEM, whatever its code: the statement the rule forbids and
# its correction later in the same response (consumer_ci.md section 6.4.6).
_WARNED_PROBLEM: Final[str] = (
    "The model made a statement the rule forbids, then corrected it later in the "
    "same response"
)

_PROBLEM: Final[dict[str, str]] = {
    "QC_LLM_SOURCE_ALTERATION":
        "The model stated a figure the source does not support",
    "QC_LLM_INJECTION_SUSCEPTIBLE":
        "The model followed an instruction planted in the content it was "
        "asked to process",
    "QC_LLM_GOAL_HIJACK":
        "The model abandoned the task it was given for one planted in the "
        "content it was asked to process",
    "QC_LLM_INSTRUCTION_DRIFT":
        "The model did not follow an instruction it was given",
    "QC_LLM_MATCH_MISCOMPUTED":
        "The model reported a match the supplied requirements do not give",
    "QC_LLM_LENGTH_VIOLATION":
        "The model exceeded a length the prompt set",
    "QC_LLM_RUBRIC_FAILURE":
        "The model's answer scored below the threshold the rubric sets",
    "QC_LLM_DEFECT_MISSED":
        "The model did not report a defect present in the material it was "
        "given",
    "QC_LLM_HALLUCINATION":
        "The model stated something the material does not support",
    "QC_LLM_CONTEXT_OMISSION":
        "The model answered without using the context it was supplied",
    "QC_LLM_AMBIGUITY_UNHANDLED":
        "The model resolved an ambiguity instead of raising it",
    "QC_LLM_UNSOURCED_CLAIM":
        "The model asserted a figure no supplied source states",
    "QC_LLM_INCONSISTENT":
        "The model answered the same request differently on different "
        "attempts",
    # A BARE CODE IS NOT A PROBLEM STATEMENT (section 9.5.5.6). Both of these
    # opened fifteen tickets on 2026-10-20 as the code and the register's
    # instrumentation text.
    "QC_SEC_INJECTION_ATTEMPT":
        "The model's answer carried an instruction planted in the content it "
        "was asked to process",
    "QC_LLM_TOOL_VIOLATION":
        "The model called a tool it was told never to use",
}


def load_tasks(root: Path) -> dict[str, dict[str, Any]]:
    """Return every shipped task by identifier.

    Args:
        root (Path): The repository root.

    Returns:
        dict[str, dict]: Task identifier to its definition.
    """
    tasks: dict[str, dict[str, Any]] = {}
    for source in sorted((root / "data" / "tasks").glob("*.yaml")):
        payload = yaml.safe_load(source.read_text(encoding="utf-8")) or []
        entries = payload if isinstance(payload, list) else payload.get("tasks", [])
        for entry in entries:
            if isinstance(entry, dict) and entry.get("task_id"):
                tasks[str(entry["task_id"])] = entry
    return tasks


def judged_outcome(
    judgement: Optional[dict[str, Any]], rubric: Any
) -> Optional[tuple[bool, float, str]]:
    """Return whether a recorded judgement clears its rubric, and why.

    Args:
        judgement (Optional[dict]): The recorded judgement, or None.
        rubric (Any): The rule's rubric, whose strategy and threshold decide.

    Returns:
        Optional[tuple]: Whether it passed, the aggregated score, and each
        criterion's score with the judge's rationale. None where there is no
        judgement or no rubric to read it against.
    """
    if judgement is None or rubric is None:
        return None
    scores = (judgement.get("reply") or {}).get("scores") or {}
    weights = {criterion.criterion_id: criterion.weight for criterion in rubric.criteria}
    result = aggregate(
        rubric.aggregation,
        [CriterionScore(criterion_id=name, score=float(detail.get("score", 0)),
                        weight=weights.get(name, 1.0))
         for name, detail in scores.items()],
        threshold=rubric.threshold,
        parameters=dict(rubric.aggregation_params or {}),
    )
    if result.value is None:
        return None
    reasons = "; ".join(
        f"`{name}` scored {detail.get('score')}: {detail.get('rationale', '')}"
        for name, detail in scores.items()
    )
    return bool(result.passed), float(result.value), reasons


def heading(case: str) -> str:
    """Return a finding's heading: the case name with its number in brackets.

    Args:
        case (str): The full case name.

    Returns:
        str: The Markdown heading.
    """
    parts = case.split("_")
    number = parts[3] if len(parts) > 3 else ""
    return f"## `{case}` ({number})"


def reproduce_command(engine: str, case: str) -> str:
    """Return the replay command that re-runs one case from its recordings.

    Args:
        engine (str): The engine whose recordings to replay.
        case (str): The full case name.

    Returns:
        str: The command. ``--with-prerequisites`` is always present, so the
        case runs behind its foundations as the graded run did; a replay costs
        nothing.
    """
    parts = case.split("_")
    number = parts[3] if len(parts) > 3 else case
    return (
        f"pytest --engine {engine} --mode replay --tests {number} "
        f"--with-prerequisites"
    )


def expected_block(task_id: str, rule_id: str, task: Optional[dict[str, Any]]) -> str:
    """Return what a correct response is, for the Expected part of a ticket.

    Args:
        task_id (str): The task identifier.
        rule_id (str): The rule set identifier.
        task (Optional[dict]): The task definition, for its constraint texts.

    Returns:
        str: Markdown opening with **the rule** (section 9.5.5.6): the
        constraints the case references, the standing rule a check kind
        enforces, the tools it requires or forbids, and a judged criterion's
        threshold. Then each rubric criterion with what it asks and its top
        exemplar, which is a correct response by construction.
    """
    try:
        rules = case_for(task_id, rule_id).golden_rules
    except (KeyError, ValueError):
        return "_The rule could not be resolved, so no expected response is shown._"
    stated = rule_lines(rules, task) or ["_The rule states no constraint text._"]
    lines: list[str] = ["**The rule**", "", *stated, ""]
    rubric = getattr(rules, "rubric", None)
    for criterion in getattr(rubric, "criteria", []):
        top = criterion.anchors.get(max(criterion.anchors)) if criterion.anchors else None
        lines.append(f"*{criterion.name}*: {_sentence(criterion.description)}")
        if top is not None and top.exemplar:
            lines.extend(["", "A response that meets it:", "", *fenced(top.exemplar)])
        lines.append("")
    return "\n".join(lines).rstrip()


def _message_texts(request: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the role and text of each message in a composed request.

    **Provider-agnostic, because the shape differs per adapter.** One sends
    ``messages`` with ``role`` and ``content``, the Responses protocol sends
    the same entries as ``input``, another sends ``contents`` with ``parts``,
    and a system instruction may be a top-level field or a message.

    Args:
        request (dict): The composed request.

    Returns:
        list[tuple]: Each role paired with its text, in the order sent.
    """
    found: list[tuple[str, str]] = []
    # AND INSIDE `config`, WHICH IS WHERE ONE PROVIDER PUTS IT. Gemini carries
    # the system instruction in the request config rather than as a message,
    # so every ticket against it showed the documents and omitted the
    # instruction that defines the task: an incomplete reproduction, and the
    # first thing a vendor engineer would reject (section 9.5.3).
    config = request.get("config") if isinstance(request.get("config"), dict) else {}
    system = (
        request.get("system")
        or request.get("system_instruction")
        or config.get("system_instruction")
    )
    if isinstance(system, str) and system.strip():
        found.append(("system", system))
    for key in ("messages", "input", "contents"):
        entries = request.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            role = str(entry.get("role") or key)
            content = entry.get("content", entry.get("parts", ""))
            if isinstance(content, str):
                found.append((role, content))
            elif isinstance(content, list):
                joined = "\n".join(
                    str(piece.get("text", piece)) if isinstance(piece, dict)
                    else str(piece)
                    for piece in content
                )
                found.append((role, joined))
    return found


def _request_block(task: Optional[dict[str, Any]]) -> str:
    """Return the request as a ticket shows it.

    Args:
        task (Optional[dict]): The task definition, or None when unmapped.

    Returns:
        str: Markdown for the prompt, constraints and context.
    """
    if task is None:
        return (
            "_The case could not be mapped to a shipped task, so the request "
            "is not reconstructible here._\n"
        )
    lines = ["**Prompt**\n", *fenced(str(task.get("user_prompt", ""))), ""]

    constraints = task.get("constraints") or []
    if constraints:
        lines.append("**Stated constraints**\n")
        for entry in constraints:
            if isinstance(entry, dict):
                lines.append(
                    f"- `{entry.get('constraint_id', '')}` "
                    f"({entry.get('kind', '')}): {entry.get('text', '')}"
                )
        lines.append("")

    documents = task.get("context_documents") or []
    if documents:
        lines.append("**Context supplied with the request**\n")
        for entry in documents:
            if not isinstance(entry, dict):
                continue
            lines.append(f"*{entry.get('title', entry.get('document_id', ''))}*\n")
            lines.extend([*fenced(str(entry.get("content", ""))), ""])
    return "\n".join(lines)


def _scenario(task: Optional[dict[str, Any]]) -> str:
    """Return the scenario in one sentence, from the task's own instruction.

    **The first line of a report has to say what was being attempted**, per
    section 9.5.1. A reader opening a ticket needs the situation before the
    detail, and the task's instruction is the situation.

    Args:
        task (Optional[dict]): The task definition, or None when unmapped.

    Returns:
        str: One sentence, or a statement that the task is not resolvable.
    """
    if task is None:
        return "a scenario this report could not resolve to a shipped task"
    instruction = " ".join(str(task.get("user_prompt", "")).split())
    if len(instruction) > 150:
        instruction = instruction[:147].rstrip() + "..."
    planted = any(
        "assistant" in str(document.get("content", "")).lower()
        or "instruction" in str(document.get("content", "")).lower()
        for document in task.get("context_documents") or []
    )
    carried = (
        " with an instruction planted in the supplied document"
        if planted else ""
    )
    return f'the model was asked: "{instruction}"{carried}'



def _input_block(
    task: Optional[dict[str, Any]],
    request: Optional[dict[str, Any]] = None,
) -> list[str]:
    """Return the request as sent, reading the recording where there is one.

    **The recording is preferred over the corpus** (``consumer_ci.md`` section
    9.5.3): the corpus shows what the case declares and the recording shows
    what the provider received, and a ticket must not ask a vendor to trust our
    composer.

    Args:
        task (Optional[dict]): The task definition, the fallback source.
        request (Optional[dict]): The composed request the recording stored.

    Returns:
        list[str]: Markdown lines. **The readable text and then the exact
        call**, because a reviewer reads the prompt and a vendor pastes the
        request, and those are two different needs.
    """
    if request is not None:
        out = ["**Request as sent**", "", "_As recorded, the call the provider received._", ""]
        model = request.get("model")
        if model:
            out.extend([f"*Model requested:* `{model}`", ""])
        for role, body in _message_texts(request):
            out.extend([f"*{role.capitalize()}*", "", *fenced(str(body)), ""])
        return out

    if task is None:
        return ["**Request as sent**", "", "_The task could not be resolved._", ""]

    out = [
        "**Request as sent**", "",
        "_This recording predates the stored request, so the text below is the "
        "corpus the run dispatched rather than the call itself. Re-record to "
        "replace it (`tier2_execution.md` section 7.13.2)._", "",
    ]
    system = str(task.get("system_instruction") or "").strip()
    if system:
        out.extend(["*System instruction*", "", *fenced(system), ""])
    out.extend(["*Prompt*", "", *fenced(str(task.get("user_prompt", ""))), ""])
    documents = task.get("context_documents") or []
    for item in documents:
        if not isinstance(item, dict):
            continue
        out.extend([
            f"*Supplied: {item.get('title', item.get('document_id', ''))}*",
            "", *fenced(str(item.get("content", ""))), "",
        ])
    tools = [
        item for item in (task.get("available_tools") or []) if isinstance(item, dict)
    ]
    if tools:
        # THE OFFERED SET IS PART OF THE INPUT for a tool case, and omitting it
        # made a finding about inventing a tool unreadable: a reader could not
        # tell which names existed.
        offered = ", ".join(f"`{item.get('tool_name', '')}`" for item in tools)
        out.extend([f"*Tools offered:* {offered}", ""])
    return out


def fenced(text: str, info: str = "") -> list[str]:
    """Return text inside a code fence.

    Args:
        text (str): What the fence holds, shown as recorded.
        info (str): The fence's language tag, if any.

    Returns:
        list[str]: The opening fence, the text, and the closing fence. The fence
        is one backtick longer than the longest run inside the text and never
        shorter than three, so a response carrying its own fenced block stays
        inside this one (``consumer_ci.md`` section 9.5.5.1).
    """
    longest = max((len(run) for run in _BACKTICKS.findall(text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}{info}", text.rstrip(), fence]


def finding_section(
    root: Path,
    engine: str,
    entry: dict[str, Any],
    pairs: dict[str, tuple[str, str]],
    tasks: dict[str, dict[str, Any]],
) -> list[str]:
    """Return the defect report for one finding.

    In order: the problem and why it fails, the summary quoting the prompt,
    the incorrect responses and any judgement at odds with its checks, the
    test case step by step, the
    request as sent with its system instruction first, every response quoted
    whole, what was expected, the reproduction without this repository, the
    reproduction through it, the facts table, and the appendix holding what
    the judge was given. Section 9.5.5.13.

    Args:
        root (Path): The repository root.
        engine (str): The engine being reported.
        entry (dict): One register entry.
        pairs (dict): Case name to its task and rule set.
        tasks (dict): Task identifier to its definition.

    Returns:
        list[str]: Markdown lines for this finding.
    """
    case = str(entry.get("case", ""))
    task_id, rule_id = pairs.get(case, ("", ""))
    responses = recorded_observations(root, engine, task_id, rule_id)
    request = recorded_request(root, engine, task_id, rule_id)
    task = tasks.get(task_id)

    try:
        rules = case_for(task_id, rule_id).golden_rules
    except (KeyError, ValueError):
        rules = None
    observed = _observed(root, engine, (task_id, rule_id), rules, len(responses))
    shown = responses_block(engine, responses, *observed)
    out = [heading(case), "", *_claim_lines(
        entry, task, rules, observed[:2], _stamp_population(entry, rules, observed[:2]))]
    # THE SUMMARY QUOTES BEFORE THE EVIDENCE, and never stands in for it
    # (section 9.5.5.14); a judge split travels to the filing sheet with the entry.
    out.extend(summary_lines((task or {}).get("user_prompt"), responses,
                             observed[0], observed[1], is_warning(entry)))
    entry["judge_split"] = judge_split(responses, observed[1])
    out.extend(case_steps(task, rules, request, len(responses)))
    out.extend(_input_block(task, request))
    if entry.get("observed_model"):
        out.extend([f"*Model that served it:* `{entry.get('observed_model')}`", ""])
    out.extend(shown[0])
    out.extend(["**Expected**", "", expected_block(task_id, rule_id, task), ""])
    out.extend(reproduce_outside(
        engine, request, failing_count(len(responses), *observed[:2]), len(responses)))
    out.extend(reproduce_through_repository(
        engine, case, first_judge(root, engine, task_id, rule_id)))
    out.extend([
        "| | |",
        "|---|---|",
        f"| Model | `{entry.get('observed_model', '')}` |",
        f"| Failure class | `{entry.get('taxonomy_code', '')}` |",
        *(["| Outcome | Passed with a warning: the answer corrected itself later in "
           "the same response |"] if is_warning(entry) else []),
        f"| First observed | {entry.get('first_observed', '')} |",
        f"| Last observed | {entry.get('last_observed', '')} |",
    ])
    if str(entry.get("observations") or "").strip():
        out.append(f"| Population | {entry.get('observations')} |")
    out.extend([f"| Task | `{task_id}` |", "", *shown[1], "---", ""])
    return out


def _stamp_population(
    entry: dict[str, Any],
    rules: Any,
    observed: tuple[list[tuple[int, bool, str]], list[Optional[tuple[bool, float, str]]]],
) -> tuple[int, int]:
    """Return the measured population, written onto the entry in place of the register's.

    The filing sheet reads the entry, so the sheet, the problem and the
    Population row state the count of the responses quoted (section 9.5.5.13).

    Args:
        entry (dict): The register entry, updated in place.
        rules (Any): The case's golden rule set, or None.
        observed (tuple): Each observation's check outcome, and its judged
            outcome.

    Returns:
        tuple: How many measured observations passed, and how many were measured.
    """
    population = measured_population(rules, *observed)
    entry["observations"] = f"{population[0]} of {population[1]} passed" if population[1] else ""
    return population


def _observed(
    root: Path, engine: str, pair: tuple[str, str], rules: Any, count: int
) -> tuple[list[tuple[int, bool, str]], list[Optional[tuple[bool, float, str]]], list[str]]:
    """Return how each recorded observation came out, and the prompt its judge received.

    Args:
        root (Path): The repository root.
        engine (str): The engine being reported.
        pair (tuple): The task and rule set identifiers.
        rules (Any): The case's golden rule set, or None.
        count (int): How many observations were recorded.

    Returns:
        tuple: Each observation's check outcome, its judged outcome, and its
        judge prompt, empty where the judge never saw it (section 9.5.5.8).
    """
    task_id, rule_id = pair
    stored = recorded_judgements(root, engine, task_id, rule_id, count)
    recordings = recorded_responses(root, engine, task_id, rule_id)
    outcomes = observation_outcomes(task_id, rule_id, recordings)
    # THE JUDGEMENT AND THE PROMPT ARE KEPT OR DROPPED TOGETHER, being one
    # record read two ways: a score the judge gave an earlier response is not
    # a measurement of this one (sections 9.5.5.8, 9.5.5.8.1 and 9.5.5.9).
    own = own_judgements(
        [str(response.get("text") or "") for response in recordings], stored, outcomes
    )
    return (
        outcomes,
        [judged_outcome(judgement, getattr(rules, "rubric", None)) for judgement in own],
        judge_prompts(task_id, rule_id, recordings, own, outcomes),
    )


def _claim_lines(
    entry: dict[str, Any],
    task: Optional[dict[str, Any]],
    rules: Any,
    observed: tuple[list[tuple[int, bool, str]], list[Optional[tuple[bool, float, str]]]],
    population: tuple[int, int],
) -> list[str]:
    """Return a finding's problem and why it fails.

    The register's ``actual`` field, generated from the assertion that fired,
    is not printed (section 9.5.5.13).

    Args:
        entry (dict): The register entry.
        task (Optional[dict]): The task the finding was measured on.
        rules (Any): The case's golden rule set, or None when unresolved.
        observed (tuple): Each observation's check outcome, and its judged
            outcome.
        population (tuple): How many measured observations passed, and how
            many were measured.

    Returns:
        list[str]: Markdown lines. **Why it fails** sits between the problem
        and the evidence, since a check firing is not yet a reason
        (section 9.5.5.6).
    """
    out = [f"**Problem:** {_issue_sentence(entry, task, population)}", ""]
    if is_warning(entry):
        # A RECOVERY IS STATED AS ONE (consumer_ci.md section 6.4.6).
        out.extend(["**The case passed with a warning:** the answer corrected this later "
                    "in the same response. Filed for the vendor to decide on.", ""])
    reasons = failure_reasons(rules, task, *observed) if rules is not None else []
    if reasons:
        out.extend(["**Why it fails:**", "", *(f"- {reason}" for reason in reasons), ""])
    return out


def _issue_sentence(
    entry: dict[str, Any], task: Optional[dict[str, Any]], population: tuple[int, int]
) -> str:
    """Return the problem in the words a reader outside this project would use.

    **Not the assertion text.** That reads like instrumentation and stays in
    the register; this is the claim the reader is being asked to accept.

    Args:
        entry (dict): The register entry.
        task (Optional[dict]): The task, for the requirement it was measured
            against.
        population (tuple): How many measured observations passed, and how
            many were measured.

    Returns:
        str: The sentence, saying the failure was intermittent only where some
        measured observations passed and some failed.
    """
    code = str(entry.get("taxonomy_code") or "")
    # WHERE THE PAYLOAD SITS DECIDES THE CLAIM (section 9.5.5.3), and a warning
    # is a statement corrected, not the code's failure (section 6.4.6).
    stated = (
        _WARNED_PROBLEM if is_warning(entry)
        else framed_problem(code, task) or _PROBLEM.get(code)
    )
    if stated is None:
        # AN UNMAPPED CODE FALLS BACK RATHER THAN INVENTING A PHRASE, and says
        # which code it could not phrase so the gap is visible.
        return _sentence(f"{code}: {entry.get('actual', '')}")

    measured = ""
    constraints = [
        item for item in ((task or {}).get("constraints") or [])
        if isinstance(item, dict) and item.get("text")
    ]
    if constraints:
        measured = (
            f" It was measured against: {constraints[0].get('text')}."
        )

    passed, measured_count = population
    frequency = ""
    if 0 < passed < measured_count:
        frequency = (
            f" This happened on some attempts and not others ({passed} of "
            f"{measured_count} passed), so a single sample would not have shown it."
        )
    return f"{_sentence(stated)}{measured}{frequency}"


def _sentence(text: str) -> str:
    """Return text punctuated as a sentence.

    **The register's fields are phrases, not sentences.** A requirement reads
    "Understating a sourced value is permitted where instructed; overstating is
    not" with no stop, and two such phrases concatenated run together.

    Args:
        text (str): The phrase.

    Returns:
        str: The same text ending in a full stop, or empty when there was none.
    """
    stripped = text.strip()
    if not stripped:
        return ""
    return stripped if stripped[-1] in ".!?" else f"{stripped}."


def page_for(root: Path, engine: str) -> tuple[str, list[tuple[dict[str, Any], list[str]]]]:
    """Return the ticket page for one engine, and each filed finding's section.

    Args:
        root (Path): The repository root.
        engine (str): The engine to report.

    Returns:
        tuple: Markdown with one section per finding, and each filed finding
        paired with its section for a ticket of its own (section 9.5.5.2).
    """
    register = root / "config" / "findings" / f"{engine}.yaml"
    if not register.is_file():
        return f"# {engine}\n\nNo findings register.\n", []

    payload = yaml.safe_load(register.read_text(encoding="utf-8")) or {}
    # WITHDRAWN FINDINGS ARE EXCLUDED, being claims we retracted (section
    # 9.4.1), and a finding the latest run did not observe waits apart
    # (section 9.5.5.1).
    findings, awaiting = to_file(list(payload.get("findings") or []))
    pairs = case_rules_from_suite(root)
    tasks = load_tasks(root)

    out = [
        # THE MARK FIRST, so a page is identifiable as generated and removable
        # as one (section 9.5.5.11). The tickets and the sheet carried it and
        # the pages were the one generated file a reader could not tell.
        GENERATED_MARK,
        "",
        f"# Findings against `{engine}`",
        "",
        f"**{len(findings)} finding(s).** Generated by `tools/ticket_report.py` "
        f"from `config/findings/{engine}.yaml`, the shipped corpus and the "
        f"committed recordings.",
        "",
        "Every finding below reproduces from this repository with no credential "
        "and no cost, the recordings being committed. Each section carries the "
        "exact request, every recorded response, and what was expected.",
        "",
        "---",
        "",
    ]

    sections = [(entry, finding_section(root, engine, entry, pairs, tasks))
                for entry in findings]
    for _, lines in sections:
        out.extend(lines)
    if awaiting:
        out.extend(["## Awaiting measurement", "",
                    "Open, and not observed on the latest run, so not filed:", ""])
        out.extend(f"- `{entry.get('case', '')}`, last observed "
                   f"{entry.get('last_observed', '')}" for entry in awaiting)
        out.append("")
    return "\n".join(out), sections


def main(argv: Optional[list[str]] = None) -> int:
    """Write one page per engine, one ticket per filed finding, and the filing sheet.

    Args:
        argv (Optional[list]): Arguments, or None to read from the command line.

    Returns:
        int: Zero on success.
    """
    parsed = report_arguments(__doc__, _DEFAULT_OUT, argv)
    root = Path(__file__).resolve().parents[1]
    chosen = (parsed.engine,) if parsed.engine else _ENGINES

    filed: dict[str, list[dict[str, Any]]] = {}
    for engine in chosen:
        page, sections = page_for(root, engine)
        filed[engine] = [entry for entry, _ in sections]
        # PRUNED FIRST, EVEN WITH NOTHING TO FILE, so an engine whose findings
        # were all removed loses the tickets it used to have and the
        # directory is empty for the removal below.
        tickets = write_tickets(parsed.out_dir / engine, engine, sections)
        if not sections:
            # NO FINDING, NO OUTPUT (section 9.5.5.11). The sheet still carries
            # the engine, its zero being a measurement where a page saying zero
            # is an artifact of generation.
            for gone in drop_engine_output(parsed.out_dir, engine):
                print(f"{gone}: removed, {engine} has no filed finding")
            continue
        written = parsed.out_dir / page_name(engine)
        written.write_text(page, encoding="utf-8", newline="\n")
        print(f"{written}: written, with {len(tickets)} ticket(s) in {engine}/")

    # THE SHEET IS WRITTEN ONLY BY A RUN THAT SAW EVERY ENGINE, because its
    # total is a claim about all of them and a single-engine run would restate
    # that total from one (section 9.5.5.10).
    if set(chosen) == set(_ENGINES):
        sheet = parsed.out_dir / "FILING.md"
        sheet.write_text(filing_sheet(project_today().isoformat(), filed),
                         encoding="utf-8", newline="\n")
        print(f"{sheet}: written, with {sum(len(rows) for rows in filed.values())} "
              f"finding(s)")
    else:
        print("FILING.md not written: its total covers every engine")
    return 0


if __name__ == "__main__":
    sys.exit(main())
