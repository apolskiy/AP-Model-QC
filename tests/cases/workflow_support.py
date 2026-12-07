# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Support code reading the CI workflow definitions, for the cases that check them.

Created: 2026-10-03
Last updated: 2026-12-07

This file contains ``load``, ``jobs`` and ``needs``, which parse a workflow and its job
graph; ``triggers`` and ``dispatch_inputs_of``, which read what starts a workflow;
``sends_prompts`` and ``writes_contents``, which read whether a workflow reaches a live
environment and whether a job holds write; ``run_lines``, which returns each step's
run body, following a local ``uses:`` and reading each input reference there as the
value the step passed;
``selects_a_graded_marker`` and ``graded_invocations``, which find the pytest calls that
run graded cases; ``floor_conditions``, ``band_action_inputs`` and
``band_definition_runs``, which read the shared band definition; and
``cases_by_priority`` and ``repository_root``; ``carrier_retentions``, which
finds each carrier upload and the retention it declares; and ``rerun_problems``,
which reports each job sending prompts that can be rerun and each other job that
refuses a rerun.

**``mqc_uni_workflows.py``, ``mqc_uni_engine_jobs.py`` and ``mqc_uni_band_gating.py``
import it**, all in the ``unit`` precondition gate, so every check on a workflow reads
the workflow one way.

Extracted 2026-10-03, when the engine-separation cases took
``mqc_uni_workflows.py`` past the thousand-line ceiling and two modules needed
the same readers. **A duplicated reader drifts**, and a case comparing against
a stale copy of a workflow reports about the copy.

**Not a test module.** ``pytest.ini`` collects ``mqc_*.py``, so this name sits
outside that pattern deliberately, which is the arrangement
``graded_support.py`` already uses.
"""

import re
from pathlib import Path
from typing import Any, Final, Optional

import yaml

WORKFLOWS: Final[Path] = Path(__file__).resolve().parents[2] / ".github" / "workflows"

# The markers a graded invocation selects. "sec" is the dangerous one, being a
# substring of section, second, security and secret.
GRADED_MARKERS: Final[tuple[str, ...]] = ("evaluator", "tool", "sec")


def load(name: str) -> dict[str, Any]:
    """Return one workflow definition, parsed.

    Args:
        name (str): The filename inside the workflows directory.

    Returns:
        dict: The parsed document.
    """
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def jobs(workflow: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return a workflow's jobs.

    Args:
        workflow (dict): The parsed document.

    Returns:
        dict: Job name to its definition.
    """
    return workflow.get("jobs") or {}


def needs(job: dict[str, Any]) -> list[str]:
    """Return what a job declares it needs, however it spells it.

    Args:
        job (dict): The job definition.

    Returns:
        list[str]: The job names, which a single dependency may give as a
        string rather than a list.
    """
    declared = job.get("needs") or []
    return [declared] if isinstance(declared, str) else list(declared)


# THE ENVIRONMENTS HOLDING PROVIDER KEYS: a job naming one sends prompts.
LIVE_ENVIRONMENTS: Final[frozenset[str]] = frozenset({"live", "debug_live"})


def triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    """Return a workflow's triggers, however the parser keyed ``on``.

    Args:
        workflow (dict): A parsed workflow.

    Returns:
        dict: The triggers, empty where none are declared.
    """
    declared = workflow.get(True) or workflow.get("on") or {}
    return declared if isinstance(declared, dict) else {str(declared): {}}


def dispatch_inputs_of(workflow: dict[str, Any]) -> dict[str, Any]:
    """Return a workflow's dispatch inputs.

    Args:
        workflow (dict): A parsed workflow.

    Returns:
        dict: The inputs, empty where the workflow is not dispatched.
    """
    return (triggers(workflow).get("workflow_dispatch") or {}).get("inputs") or {}


def sends_prompts(name: str) -> bool:
    """Return whether a workflow has a job in a live environment, itself or by a call.

    Args:
        name (str): The workflow's file name.

    Returns:
        bool: True when one of its jobs, or of a workflow it calls, names an
        environment holding provider keys.
    """
    for job in jobs(load(name)).values():
        declared = job.get("environment") or ""
        environment = declared.get("name") if isinstance(declared, dict) else declared
        if environment in LIVE_ENVIRONMENTS:
            return True
        called = str(job.get("uses") or "")
        if called.startswith("./.github/workflows/") and sends_prompts(called.rsplit("/", 1)[1]):
            return True
    return False


def writes_contents(job: dict[str, Any]) -> bool:
    """Return whether a job asks for write on the repository's contents.

    Args:
        job (dict): A parsed job.

    Returns:
        bool: True when its permissions give ``contents: write``.
    """
    permissions = job.get("permissions") or {}
    return isinstance(permissions, dict) and permissions.get("contents") == "write"


def run_lines(job: dict[str, Any], root: Optional[Path] = None) -> list[str]:
    """Return each step's run body with continuations folded, following a local uses.

    **Folded, because a graded invocation spans several lines.** A matcher
    reading raw lines would see the marker on one and the runner on another.

    **A local `uses:` is followed**, so a command factored into a composite
    action is still read as part of the job that uses it. Eight call sites read
    the pytest invocation out of a job, and a check that stops finding it
    reports agreement having read nothing: a green that means nothing was
    checked (harness `harness_ci_pipeline.md` section 8.4).

    **A third-party action is not followed.** `actions/checkout@v5` is not this
    repository's prose and its contents are not ours to assert.

    Args:
        job (dict): The job definition.
        root (Optional[Path]): The repository root, needed to resolve a local
            `uses:`. **Absent reads only the job's own steps**, which keeps
            every existing caller working and is why the parameter is optional
            rather than required.

    Returns:
        list[str]: One folded body per step that has one, the followed
        definitions' bodies included.

    Raises:
        ValueError: With ``QC_HARNESS_PARSER_ERROR`` when a local ``uses:``
            names a path that is not there. A workflow referring to a
            definition that does not exist is broken, and returning the lines
            it did find would report on a workflow that cannot run.
    """
    folded: list[str] = []
    for step in job.get("steps") or []:
        body = str((step or {}).get("run") or "")
        if body:
            folded.append(re.sub(r"\\\s*\n\s*", " ", body))
        reference = str((step or {}).get("uses") or "")
        if root is not None and reference.startswith("./"):
            folded.extend(
                _referenced_run_lines(root, reference, dict((step or {}).get("with") or {}))
            )
    return folded


# AN INPUT REFERENCE INSIDE A FOLLOWED DEFINITION, which reads as the value the
# step passed. Without it every job calling the shared band definition read as
# `--mode ${{ inputs.mode }}`, so no check could tell a replayed band from a
# live one (`consumer_ci.md` section 7.8.1).
_INPUT_REFERENCE: Final[re.Pattern] = re.compile(r"\$\{\{\s*inputs\.([A-Za-z0-9_-]+)\s*\}\}")


def _referenced_run_lines(
    root: Path, reference: str, values: Optional[dict[str, Any]] = None
) -> list[str]:
    """Return the run bodies a local `uses:` reference contributes, its inputs resolved.

    Each ``${{ inputs.<name> }}`` in the definition reads as the value the
    step passed under ``with:``, or the definition's declared default where it
    passed none; a name with neither is left as written.

    Args:
        root (Path): The repository root.
        reference (str): The ``uses:`` value, beginning with ``./``.
        values (Optional[dict]): What the step passed under ``with:``.

    Returns:
        list[str]: The referenced definition's folded run bodies.

    Raises:
        ValueError: With ``QC_HARNESS_PARSER_ERROR`` when the reference names
            no readable definition.
    """
    target = root / reference[2:]
    candidates = (
        [target] if target.suffix in (".yml", ".yaml")
        else [target / "action.yml", target / "action.yaml"]
    )
    for candidate in candidates:
        if not candidate.is_file():
            continue
        parsed = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
        # A COMPOSITE ACTION KEEPS ITS STEPS UNDER `runs`; A CALLED WORKFLOW
        # KEEPS THEM UNDER EACH JOB. Both are read, because both are places a
        # command can be factored to.
        inner = [parsed.get("runs") or {}]
        inner.extend((parsed.get("jobs") or {}).values())
        bodies: list[str] = []
        for definition in inner:
            bodies.extend(run_lines(definition, root))
        declared = parsed.get("inputs") or {}
        if not declared:
            # A CALLED WORKFLOW DECLARES ITS INPUTS UNDER ITS TRIGGER.
            trigger = parsed.get("on") or parsed.get(True) or {}
            declared = ((trigger.get("workflow_call") or {}) if isinstance(trigger, dict)
                        else {}).get("inputs") or {}
        resolved = {
            name: str((spec or {}).get("default", "")) for name, spec in declared.items()
            if isinstance(spec, dict) and "default" in spec
        }
        resolved.update({name: str(value) for name, value in (values or {}).items()})
        return [
            _INPUT_REFERENCE.sub(
                lambda found: resolved.get(found.group(1), found.group(0)), body
            )
            for body in bodies
        ]
    raise ValueError(
        f"QC_HARNESS_PARSER_ERROR: a workflow uses {reference!r} and no "
        f"definition is there, so the workflow cannot run and this reader "
        f"would report on one that does not exist"
    )


def selects_a_graded_marker(line: str) -> bool:
    """Report whether a run body invokes pytest selecting a graded marker.

    Args:
        line (str): One step's run body, continuations folded.

    Returns:
        bool: True where a ``-m`` expression names a graded marker as a whole
        word. **A computed expression selects nothing here**, which is
        unchanged: a dispatch passing a marker through an input never carried a
        literal one to match.
    """
    if "pytest" not in line:
        return False
    for quoted, bare in re.findall(r'-m\s+(?:"([^"]*)"|(\S+))', line):
        selected = quoted or bare
        if any(
            re.search(rf"\b{re.escape(marker)}\b", selected)
            for marker in GRADED_MARKERS
        ):
            return True
    return False


def graded_invocations(
    job: dict[str, Any], root: Optional[Path] = None
) -> list[str]:
    """Return every graded invocation a job makes.

    Args:
        job (dict): The job definition.
        root (Optional[Path]): The repository root, so a local ``uses:`` is
            followed (harness `harness_ci_pipeline.md` section 8.4).

    Returns:
        list[str]: The folded run bodies that select a graded marker.
    """
    return [
        line for line in run_lines(job, root)
        if selects_a_graded_marker(line)
    ]


def floor_conditions(root: Path) -> list[str]:
    """Return the condition on each floor step in the shared band definition.

    **The step lives in the definition, not in the job.** A job names its band
    and the definition owns the procedure, so a reader asking whether a floor
    runs on a red band asks the definition (`consumer_ci.md` section 3.12.7).

    Args:
        root (Path): The repository root.

    Returns:
        list[str]: One condition per step invoking the floor, empty where the
        definition invokes it nowhere.

    Raises:
        ValueError: With ``QC_HARNESS_PARSER_ERROR`` when the definition is
            absent. A caller asking about a definition that is not there must
            not be told there are no floor steps.
    """
    definition = root / ".github" / "actions" / "band" / "action.yml"
    if not definition.is_file():
        raise ValueError(
            f"QC_HARNESS_PARSER_ERROR: {definition} is absent, so no band "
            f"definition could be read and its floor steps cannot be assessed"
        )
    parsed = yaml.safe_load(definition.read_text(encoding="utf-8")) or {}
    return [
        str(step.get("if", ""))
        for step in (parsed.get("runs") or {}).get("steps") or []
        if "band_floor" in str(step.get("run", ""))
    ]


def repository_root() -> Path:
    """Return this repository's root.

    **Needed so a reader follows a local `uses:`.** A command factored into a
    composite action is still the job's command, and a reader without the root
    finds neither it nor anything else that moves later (harness
    `harness_ci_pipeline.md` section 8.4).

    Returns:
        Path: The root, three levels above this module.
    """
    return Path(__file__).resolve().parents[2]


# THE ONE BAND DEFINITION EVERY GRADED JOB CALLS, named once so a case and a
# workflow cannot disagree about where it lives (`consumer_ci.md` 3.12.7).
BAND_ACTION: Final[str] = "./.github/actions/band"

# WHERE A BAND SPLITS. A band job selecting more than this many cases becomes
# its own priorities: one threshold rather than a runway and a ceiling, because
# a band job's size changes only when somebody adds a case.
BAND_CASE_CEILING: Final[int] = 1000


def band_action_inputs(root: Path) -> dict[str, Any]:
    """Return the inputs the shared band definition declares.

    Args:
        root (Path): The repository root.

    Returns:
        dict[str, Any]: Input name to its declaration.

    Raises:
        ValueError: With ``QC_HARNESS_PARSER_ERROR`` when the definition is
            absent, so a caller is never told it declares no inputs.
    """
    definition = root / ".github" / "actions" / "band" / "action.yml"
    if not definition.is_file():
        raise ValueError(
            f"QC_HARNESS_PARSER_ERROR: {definition} is absent, so the band "
            f"definition declares nothing a caller could be checked against"
        )
    parsed = yaml.safe_load(definition.read_text(encoding="utf-8")) or {}
    return dict(parsed.get("inputs") or {})


def band_definition_runs(root: Path) -> list[str]:
    """Return the run body of each step in the shared band definition, in order.

    **The steps are where the band's gating lives.** A composite step cannot
    carry ``continue-on-error``, so which step exits with what is the whole of
    whether a band's floor decides it (`consumer_ci.md` section 3.12.2).

    Args:
        root (Path): The repository root.

    Returns:
        list[str]: One run body per step, empty for a step that runs nothing.

    Raises:
        ValueError: With ``QC_HARNESS_PARSER_ERROR`` when the definition is
            absent, so a caller is never told its steps run nothing.
    """
    definition = root / ".github" / "actions" / "band" / "action.yml"
    if not definition.is_file():
        raise ValueError(
            f"QC_HARNESS_PARSER_ERROR: {definition} is absent, so the band "
            f"definition's steps cannot be read"
        )
    parsed = yaml.safe_load(definition.read_text(encoding="utf-8")) or {}
    return [
        str(step.get("run", ""))
        for step in (parsed.get("runs") or {}).get("steps") or []
    ]


def cases_by_priority() -> dict[int, int]:
    """Return how many graded cases each priority holds.

    **Read from the shipped corpus**, so the count a band job selects is the
    count it will actually select rather than a figure stored beside it.

    Returns:
        dict[int, int]: Priority to case count, priorities with no case absent.
    """
    # IMPORTED HERE, NOT AT MODULE SCOPE. `graded_support` loads the whole
    # corpus on import, and the workflow cases that read this module do
    # not need it: paying for the corpus to check a YAML file would make
    # every workflow case slower for one caller's benefit.
    # pylint: disable=import-outside-toplevel
    from tests.cases.graded_support import shipped_cases

    counted: dict[int, int] = {}
    for case in shipped_cases().values():
        priority = getattr(case.golden_rules, "priority", None)
        if priority is None:
            continue
        counted[int(priority)] = counted.get(int(priority), 0) + 1
    return counted


def carrier_retentions(
    workflow: dict[str, Any], prefixes: tuple[str, ...],
) -> list[tuple[str, str, str, str]]:
    """Return every carrier upload in a workflow with the retention it declares.

    A carrier is an upload whose artifact name opens with one of ``prefixes``.

    Args:
        workflow (dict): The parsed document.
        prefixes (tuple[str, ...]): The artifact name prefixes a carrier opens with.

    Returns:
        list[tuple[str, str, str, str]]: One ``(prefix, job, artifact,
        retention)`` per carrier upload, in job and step order; the retention is
        ``""`` where the step declares none.
    """
    found: list[tuple[str, str, str, str]] = []
    for job_name, job in jobs(workflow).items():
        for step in job.get("steps") or []:
            if not str((step or {}).get("uses", "")).startswith("actions/upload-artifact"):
                continue
            supplied = step.get("with") or {}
            artifact = str(supplied.get("name", "")).strip()
            prefix = next((entry for entry in prefixes if artifact.startswith(entry)), "")
            if prefix:
                found.append(
                    (prefix, job_name, artifact, str(supplied.get("retention-days", "")))
                )
    return found


# THE CONDITION AND THE EXIT A RERUN-REFUSING STEP CARRIES, a provider
# credential as a job or step environment reads it, and the jobs declared as
# sending no prompt though they hold one. consumer_ci.md section 3.12.1.4.
FIRST_ATTEMPT_ONLY: Final[str] = "github.run_attempt != 1"
_REFUSES: Final[str] = "exit 1"
_PROVIDER_KEY: Final[re.Pattern[str]] = re.compile(r"secrets\.[A-Z]+_API_KEY")
_SENDS_NO_PROMPT: Final[frozenset[tuple[str, str]]] = frozenset(
    {("probe-model-version.yml", "probe")}
)


def _holds_credential(job: dict[str, Any]) -> bool:
    """Return whether a job or any of its steps reads a provider credential.

    Args:
        job (dict): The job's definition.

    Returns:
        bool: True where a provider key reaches the job.
    """
    environments = [job.get("env") or {}] + [
        entry.get("env") or {} for entry in job.get("steps") or []
    ]
    return any(
        _PROVIDER_KEY.search(str(value))
        for environment in environments for value in environment.values()
    )


def _refuses_first(job: dict[str, Any]) -> bool:
    """Return whether a job's first step refuses a run attempt other than the first.

    Args:
        job (dict): The job's definition.

    Returns:
        bool: True where the first step carries the condition and exits 1.
    """
    steps = job.get("steps") or []
    return bool(steps) and (
        " ".join(str(steps[0].get("if", "")).split()) == FIRST_ATTEMPT_ONLY
        and _REFUSES in str(steps[0].get("run", ""))
    )


def _carries_refusal(job: dict[str, Any]) -> bool:
    """Return whether any step of a job carries the refusing condition.

    Args:
        job (dict): The job's definition.

    Returns:
        bool: True where a step is conditioned on a later run attempt.
    """
    return any(
        " ".join(str(entry.get("if", "")).split()) == FIRST_ATTEMPT_ONLY
        for entry in job.get("steps") or []
    )


def rerun_problems(
    workflows: dict[str, dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Return each job breaking the rerun rule, and each job that refuses a rerun.

    A job given a provider credential and not declared as sending no prompt
    must open with the refusing step, and no other job may carry it.

    Args:
        workflows (dict): Each workflow by filename, parsed.

    Returns:
        tuple: The problems, then the refusing jobs as ``<file> <job>``, sorted.
    """
    problems: list[str] = []
    refusing: list[str] = []
    for filename, workflow in workflows.items():
        for name, job in jobs(workflow).items():
            spends = _holds_credential(job) and (filename, name) not in _SENDS_NO_PROMPT
            if _refuses_first(job):
                refusing.append(f"{filename} {name}")
            if spends and not _refuses_first(job):
                problems.append(f"{filename} {name} holds a provider credential and "
                                "can be rerun")
            elif not spends and _carries_refusal(job):
                problems.append(f"{filename} {name} refuses a rerun and sends no prompt")
    return problems, sorted(refusing)
