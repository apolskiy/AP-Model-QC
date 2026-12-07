# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""pytest configuration for the case repository.

Created: 2026-09-22
Last updated: 2026-12-07

This file contains the pytest hooks for the case suite. They declare the
execution flags, record what the run was invoked with, adopt the carried
outcomes and any calibration record at session start, label severity, select
the requested bands, rest each judged case on its family's calibration and
order the cascade at collection, skip a case whose
foundation did not hold, record each assertion as a verification step, and at
the end of the session publish what the run established and any calibration
record, refuse a skipped precondition or a broken case, and print the band
lines.

pytest loads it for every run in this repository, locally and in CI, before any
case is collected. What ``pytest_sessionfinish`` publishes is what the next
band in a sequence adopts at its session start, so a foundation's outcome
decides whether its dependents in a later band run.

**A delegation, not a second configuration.** Every hook body lives in
``cmn.pytest_support`` in the harness and is called from both repositories, so
a flag cannot exist on one surface and not the other, and neither can accept a
value the other rejects.

Two conftest files registering the same flags would drift, and the symptom
would be a report contradicting the run it describes: this repository accepting
a value the harness rejects, or defaulting a flag differently and attributing
the difference to the model under test.

**The flags are not optional here.** The harness fan-out invokes this suite with
``--mode replay`` (``config/consumers.yaml``), and a flag pytest has not been
told about is an argument error before a single test runs.

**Fixtures are deliberately not inherited.** The harness fixtures build
``EvaluationCase`` records from sample payloads, which is harness test
scaffolding rather than a capability a case repository consumes. Case fixtures
belong beside the cases that use them.
"""

import importlib
import os
from typing import Any, Iterator

from pathlib import Path

import pytest

from cmn.environments import (
    deselect_unavailable_environments,
    is_precondition,
    refuse_precondition_failures,
    refuse_precondition_skips,
)
from cmn.band_summary import Alarms, Heading, result_lines, skipped_cases_from
from cmn.calibration_runs import deselect_unrequested_calibration
from cmn.config import packaged_roster_path
from cmn.broken import broken_count, broken_detail_lines, mark_broken, refuse_broken
from cmn.credential_file_loader import load_env_file, warn_orphan_credentials
from cmn.emission import begin_case, publish_result
from cmn.ended_job import ended_job_lines, refuse_ended_job
from cmn.missing_artifact import (
    label_missing_artifact_skip,
    refuse_missing_artifacts,
    skip_declared_missing,
)
from cmn.mutation_guard import imported_harness_root, refuse_if_mutating
from cmn.passw import mark_passw, passw_count, refuse_precondition_warnings
from cmn.run_context import adopt_run_context, publish_preconditions_record
from cmn.selection import (
    refuse_repeated_cases,
    select_modules,
    select_priority_bands,
    report_unresolved_selection,
    select_named_tests,
    select_traced_cases,
)
from cmn.pytest_support import (
    adopt_provenance,
    announce_test,
    add_mqc_options,
    configure_invocation,
    label_band_suite,
    label_grouping,
    label_priority_severity,
    publish_run_provenance,
    publish_run_spend,
)
from cmn.dependencies import (
    adopt_prerequisites,
    arrange_dependencies,
    enforce_dependencies,
    publish_prerequisites,
    record_from_report,
)
from cmn.prerequisites import record_rule_set_hash
from cmn.case_steps import begin_case_steps, record_assertion, record_call
from execution.adapters.registry import credential_variables
from execution.preflight import served_facts
from execution.replayed_models import forget_unit_case_replays, replayed_model_lines
from execution.request_durations import forget_unit_case_durations, request_duration_lines
from execution.timeout_in_force import timeout_lines

# EVERY ASSERTION A PRECONDITION REACHES IS A RECORDED STEP, including those in
# the support modules (harness harness_test_taxonomy.md section 8.2.4). So
# nothing under `tests` is imported before this line: a module pytest has
# already loaded cannot be rewritten, and its assertions would go unrecorded.
pytest.register_assert_rewrite("tests")

# WHAT THIS RUN MEASURED AGAINST, BUILT ONCE. Two artifacts carry it and two
# hooks write them, `pytest_configure` for the Allure properties file and a
# session fixture for the JUnit properties, so the mapping is held between
# them rather than built twice: building it twice would ask a live provider
# twice (harness `cmn_verdict_and_cli.md` section 5.6).
_RUN_PROVENANCE: dict[str, str] = {}


@pytest.fixture(name="mqc_run_provenance", scope="session", autouse=True)
def fixture_mqc_run_provenance(
    record_testsuite_property: Any, pytestconfig: pytest.Config
) -> Iterator[None]:
    """Carry the run's provenance into the JUnit report, and its spend after the last case.

    **A fixture rather than a hook, because pytest offers no other route.**
    ``record_testsuite_property`` is a session-scoped fixture, so the only way
    to reach it is to depend on it, and autouse is what makes that happen on a
    run that requested nothing.

    The provenance comes from :data:`_RUN_PROVENANCE` rather than being
    rebuilt, for the reason stated where it is declared. The spend, by role,
    is the run's dispatch session's, published after the yield, which pytest
    runs before it writes the JUnit report (``consumer_ci.md`` section 7.4.4).

    Args:
        record_testsuite_property (Any): pytest's recorder, which writes a
            property under the report's root element.
        pytestconfig (pytest.Config): The run's configuration.

    Yields:
        None: The run's cases execute while this is suspended.
    """
    publish_run_provenance(record_testsuite_property, _RUN_PROVENANCE)
    yield
    session = importlib.import_module("tests.cases.graded_support").dispatch_session(
        pytestconfig
    )
    publish_run_spend(
        record_testsuite_property, pytestconfig, _RUN_PROVENANCE, session.spend_summary()
    )


@pytest.fixture(name="mqc_setup_skips", autouse=True)
def fixture_mqc_setup_skips(request: pytest.FixtureRequest) -> None:
    """Skip a case whose foundation did not hold, or a graded case declared missing an artifact.

    **A fixture rather than the setup hook**, and one that sets up the run's
    provenance first: a skip raised in the hook comes before every fixture, so
    a band whose every case skipped published no spend total and the band after
    it could not read one (``consumer_ci.md`` section 7.8.4). The foundation is
    asked first, so a case skipped behind one keeps that cause.

    Args:
        request (pytest.FixtureRequest): The case's fixture request.

    Returns:
        None
    """
    request.getfixturevalue("mqc_run_provenance")
    enforce_dependencies(request.node)
    skip_declared_missing(request.node)


def pytest_addoption(parser: Any) -> None:
    """Declare the execution flags from the shared option registry.

    Args:
        parser (Any): pytest's parser.

    Returns:
        None
    """
    add_mqc_options(parser)


def pytest_configure(config: Any) -> None:
    """Load any local credential file, then record what the run was invoked with.

    **The file is read before anything asks for a credential**, it never
    overwrites a variable already set, and it is refused outright under CI,
    where credentials come from the GitHub Environment instead
    (`cmn_verdict_and_cli.md` section 10.34).

    Args:
        config (Any): pytest's configuration.

    Returns:
        None
    """
    root = Path(__file__).resolve().parent
    # THIS ROOT FIRST, THEN BESIDE THE ROSTER. A credential authenticates
    # against an engine and the engines are declared in the harness, so the
    # file lives there; an explicit local one still wins because
    # `load_env_file` never overwrites a variable that is already set. Two
    # calls rather than merge logic, which would be a second thing to get
    # wrong. Design section 10.34.5.
    load_env_file(root)
    load_env_file(root.parent / "AP-Harness-QC")
    warn_orphan_credentials(root, credential_variables())
    warn_orphan_credentials(root.parent / "AP-Harness-QC", credential_variables())
    configure_invocation(config)
    # WHICH MODEL THIS RUN MEASURED AGAINST, in both artifacts. This is the
    # repository whose runs are graded, so it is the one whose reports are
    # worthless without it: comparing two runs means knowing whether the model
    # moved between them, and an Actions run's results age out of retention
    # while the collected artifact does not. Harness `cmn_verdict_and_cli.md`
    # section 5.6.
    #
    # THE READER IS HANDED OVER RATHER THAN CALLED HERE. `cmn` does not import
    # `execution`, and this file is where the two already meet; when to ask is
    # the shared decision and is made there.
    _RUN_PROVENANCE.update(adopt_provenance(config, served_facts))


def pytest_collection_modifyitems(
    session: pytest.Session, config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Label severity, select the bands, rest judged cases on calibration, order the cascade.

    Args:
        session (pytest.Session): The run, which an unresolved selection
            placeholder hangs from.
        config (pytest.Config): The active pytest configuration, read for
            ``--priority``.
        items (list): The collected test items.

    Returns:
        None
    """
    # BEFORE EVERY OTHER SELECTOR. A case this environment cannot run
    # is not this run's to measure, so it leaves the total rather than
    # reporting a non-outcome inside it (`harness_test_taxonomy.md` 7.5.1).
    deselect_unavailable_environments(config, items)
    # A CALIBRATION CASE ONLY WHERE THE RUN ASKS FOR IT, under a live judge;
    # every other run drops it here, before a band counts it (harness
    # `tier3_evaluation.md` section 9.2, `consumer_ci.md` section 7.4.1).
    deselect_unrequested_calibration(config, items)
    label_priority_severity(items)
    # AND THE GROUPING A REPORT IS READ BY, from this repository's own
    # declaration (harness `harness_test_taxonomy.md` section 16).
    label_grouping(items, config.rootpath)
    # AND THE BAND A REPORT'S SUITES TAB IS NAVIGATED BY, which is what the
    # published reports here separated nothing by (harness
    # `harness_test_taxonomy.md` section 16.8).
    label_band_suite(items)
    # BEFORE THE ORDERING, because `arrange_dependencies` refuses a suite whose
    # dependencies name no collected base, and a band that had dropped its
    # foundations would be exactly that suite.
    select_priority_bands(config, items)
    # THE BEHAVIOUR SELECTORS AFTER THE BAND, so the two intersect rather than
    # one overriding the other, and both before `arrange_dependencies` for the
    # reason above. Design sections 7.7 and 7.8.
    select_modules(config, items)
    select_traced_cases(config, items)
    select_named_tests(config, items)
    # A QUARANTINED CASE IS OUTSIDE THE RUN, at every priority: a ticket stands
    # against it, so it is neither run nor counted, and it is not a skip
    # (harness `cmn_verdict_and_cli.md` section 4.6.14).
    importlib.import_module("tests.cases.quarantine_support").deselect_quarantined_cases(
        config, items, config.rootpath
    )
    # A FAMILY'S JUDGED CASES REST ON ITS CALIBRATION, collected in this run or
    # carried from the record it names: after every selector, so a dropped case
    # is not wired, and before the cascade is ordered (`consumer_ci.md`
    # sections 7.4.2 and 7.4.5). Loaded here, after the rewrite registration,
    # as `pytest_sessionstart` loads it.
    importlib.import_module("tests.cases.calibration_support").rest_on_family_calibration(
        items, config.rootpath, config
    )
    # ONE EXECUTION PER IDENTIFIER, judged on what will run. An identifier
    # collected twice refuses the run (harness design section 7.8.5).
    refuse_repeated_cases(items)
    # AFTER THE SELECTION, so nothing deselects the placeholders. A file entry
    # that matched no test is a reported skip rather than a refused run.
    report_unresolved_selection(session, items)
    # ORDERED HERE, NOT HOPED FOR. `pytest-randomly` is pinned to shuffle
    # collection, and the cascade is the one mechanism that legitimately needs
    # an order. Design section 10.28.6.
    arrange_dependencies(items)
    # ONCE THE SELECTION IS FINAL, so the context names the selection that
    # runs and whether it holds preconditions. Every row then carries it
    # (harness design `cmn_verdict_and_cli.md` section 7.1.4).
    adopt_run_context(config, items, os.environ)


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Begin a case's record, announce it, and start recording its steps.

    Its skips are raised by ``fixture_mqc_setup_skips``, after the run's
    provenance is set up.

    Args:
        item (pytest.Item): The test about to run.

    Returns:
        None
    """
    # CLEARED HERE, so a case that records nothing publishes nothing
    # rather than republishing its predecessor's measurements. Harness
    # design cmn_verdict_and_cli.md section 5.4.1.
    begin_case()
    # ANNOUNCED BEFORE ANYTHING RUNS, so a crash between here and a
    # response leaves the case's name and module behind. A traceback
    # names the line that raised, not the case that reached it.
    announce_test(item)
    # ITS STEPS ARE RECORDED FROM HERE, by the engine graded cases use
    # (harness taxonomy section 8.2.4).
    begin_case_steps(item)


def pytest_assertion_pass(item: pytest.Item, lineno: int, orig: str, expl: str) -> None:
    """Record a passing assertion as the case's next verification step.

    Args:
        item (pytest.Item): The test running.
        lineno (int): The assertion's line.
        orig (str): Its condition as written.
        expl (str): pytest's explanation, which a passing assertion does not need.

    Returns:
        None
    """
    del expl
    record_assertion(item, lineno, orig)


def pytest_runtest_teardown(item: pytest.Item) -> None:
    """Drop a unit case's replays and request durations from the tallies the closing lines read.

    Design: ``consumer_ci.md`` sections 7.1.1 and 7.1.2.

    Args:
        item (pytest.Item): The test finishing.

    Returns:
        None
    """
    forget_unit_case_replays(item)
    forget_unit_case_durations(item)


def pytest_collection_finish(session: pytest.Session) -> None:
    """Print the timeout in force per role, where the selection holds a graded case.

    Design: ``consumer_ci.md`` section 7.1.2.

    Args:
        session (pytest.Session): The run, whose selection is final.

    Returns:
        None
    """
    if all(is_precondition(item.nodeid) for item in session.items):
        return
    config = session.config
    lines = timeout_lines(
        packaged_roster_path(),
        engine=str(config.getoption("--engine") or ""),
        mode=str(config.getoption("--mode") or ""),
        judge_engine=str(config.getoption("--judge-engine") or ""),
        judge_mode=str(config.getoption("--judge-mode") or ""),
    )
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        for line in lines:
            reporter.write_line(line)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    """Record a failing assertion, or fail a precondition that verified nothing.

    Args:
        item (pytest.Item): The test running.

    Yields:
        None: The call runs inside the record.

    Returns:
        None
    """
    outcome = yield
    record_call(item, outcome)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: Any) -> Any:
    """Record whether a foundational case held, for its dependents to read.

    Args:
        item (pytest.Item): The test that ran.
        call (Any): The phase pytest is reporting on.

    Returns:
        Any: The hook result, yielded back to pytest unchanged.
    """
    outcome = yield
    # A MISSING ARTIFACT RAISED IN THE CALL is labelled as one raised at setup
    # (harness taxonomy section 5.1.3.1, design section 9.4.5).
    label_missing_artifact_skip(item, call, outcome.get_result())
    # A CRASH IS BROKEN, NOT FAILED (taxonomy section 5.1.1).
    mark_broken(outcome.get_result(), call)
    # A PASS WITH A WARNING IS COUNTED APART (taxonomy section 5.1.2).
    mark_passw(outcome.get_result(), item)
    # EVERY PHASE, not only the call. A middle link skipped by the cascade
    # reports from setup, and recording only the call phase left the next link
    # with no entry to read. Design section 10.28.5.
    record_from_report(item, outcome.get_result())
    # A DEPENDENT THAT PASSED ON A QUARANTINED FOUNDATION raises a question
    # about the foundation (`consumer_ci.md` section 4.14.2).
    importlib.import_module("tests.cases.quarantine_support").note_foundation_question(
        item, outcome.get_result()
    )
    # AND THE RECORD REACHES THE ARTIFACT. Everything was built and
    # nothing published it: a real result carried empty parameters and a
    # severity label, so a collector could not say which engine produced
    # it. Design sections 5.2 to 5.4.1.
    publish_result(item, outcome.get_result())


def pytest_sessionstart(session: pytest.Session) -> None:
    """Refuse a harness under mutation, record the corpus digest, then adopt outcomes.

    Args:
        session (pytest.Session): The starting session.

    Returns:
        None
    """
    # FIRST, because this suite imports the harness and would measure a mutant
    # (consumer_ci.md section 5.4).
    refuse_if_mutating(imported_harness_root())
    # THE DIGEST BEFORE THE ADOPTION, which compares it. Recorded later, every
    # band after P0 compared a real digest with an empty one and exited 3
    # (harness `cmn_verdict_and_cli.md` section 7.6.2).
    # LOADED HERE, after the rewrite registration above, so the support
    # modules it brings in are rewritten.
    graded_support = importlib.import_module("tests.cases.graded_support")
    record_rule_set_hash(session.config, graded_support.shipped_corpus()[1])
    adopt_prerequisites(session.config)
    # THE JUDGE'S CALIBRATION RECORD AFTER THE CARRIED BAND OUTCOMES, so its
    # families join them; a band naming none adopts nothing (`consumer_ci.md`
    # section 7.4.5).
    importlib.import_module("tests.cases.calibration_support").adopt_record(session.config)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Publish what this execution established, for the next band.

    **Written whatever the exit status.** A band that failed still established
    which of its foundations held, and that is exactly what the next band needs
    in order to skip rather than re-run.

    Args:
        session (pytest.Session): The finishing session.
        exitstatus (int): What pytest will exit with, unused here.

    Returns:
        None
    """
    del exitstatus
    publish_prerequisites(session.config)
    # AND A CALIBRATION SESSION'S RECORD, whatever its families' outcome: a
    # failed family is a measurement (`consumer_ci.md` section 7.4.5).
    importlib.import_module("tests.cases.calibration_support").publish_record(
        session.config, session.config.rootpath
    )
    # ZERO SKIPS, ENFORCED. A precondition that did not run measured
    # nothing, and pytest exits 0 on a skip: a unit job reported green
    # at 99.44% with four of them (`harness_test_taxonomy.md` 7.5.1).
    refuse_precondition_skips(session)
    # AND A FAILED PRECONDITION IS AN INSTRUMENT DEFECT, not a model finding,
    # so it exits 3 rather than pytest's 1 (taxonomy section 7.5.2).
    refuse_precondition_failures(session)
    # AND A PRECONDITION PASSES OR FAILS, never with a warning (taxonomy 5.1.2.1).
    refuse_precondition_warnings(session)
    # AND A CRASH MEASURED NOTHING EITHER (taxonomy section 5.1.1).
    refuse_broken(session)
    # AND A MISSING ARTIFACT IS A TEST OR ENVIRONMENT BUG, never a model
    # finding, so the run exits 3 (design section 9.4.5).
    refuse_missing_artifacts(session)
    # AND A JOB ENDED ON A FAILURE, a repeated candidate failure or a stopped
    # judge, exits 3 whatever passed before it (design section 6.4.5).
    refuse_ended_job(session)
    # LAST, after the refusals that raise the exit status: only a session that
    # exits 0 vouches for its preconditions (harness design section 7.1.4).
    publish_preconditions_record(session, os.environ)


def pytest_terminal_summary(
    terminalreporter: Any, exitstatus: int, config: Any
) -> None:
    """Print what this selection established, in its own terms.

    **pytest's last line reports what it did not run.** A band job ends with a
    count of deselected cases, which is every precondition plus every other
    band, and no rate divides into it. This states the band's own denominator.

    Args:
        terminalreporter (Any): pytest's reporter, carrying the statistics.
        exitstatus (int): Unused; the summary is about what ran, not the code.
        config (Any): The invocation, for the band filter.

    Returns:
        None
    """
    del exitstatus
    stats = getattr(terminalreporter, "stats", {}) or {}
    broken = broken_count(stats)
    warned = passw_count(stats)
    lines = result_lines(
        passed=len(stats.get("passed", [])) - warned,
        passw=warned,
        failed=len(stats.get("failed", [])) - broken[0],
        skips=skipped_cases_from(stats.get("skipped", [])),
        heading=Heading(
            priority=str(config.getoption("--priority") or ""),
            # THE ENGINE ONLY WHERE ONE WAS MEASURED. `--engine` carries a
            # default, so a precondition run reported "on gemini" about a run
            # that contacted nothing. A graded case having run is the signal.
            engine=(
                str(config.getoption("--engine", "") or "")
                if any(
                    not is_precondition(getattr(report, "nodeid", ""))
                    for outcome in ("passed", "failed", "skipped")
                    for report in stats.get(outcome, [])
                )
                else ""
            ),
        ),
        alarms=Alarms(
            preconditions_skipped=sum(
                1 for report in stats.get("skipped", [])
                if is_precondition(getattr(report, "nodeid", ""))
            ),
            broken=sum(broken),
        ),
    )
    # THE QUESTIONS BEFORE THE COUNTS, which stay the last lines (harness
    # `code-style.md` section 7.1).
    questions = importlib.import_module(
        "tests.cases.quarantine_support"
    ).foundation_questions()
    # AN ENDED JOB LEADS, being where the investigation starts (harness
    # `tier2_execution.md` section 8.3.4). THE MODELS REPLAYED close it, with a
    # warning where one differs from the run's (section 7.1.1), after the
    # request durations (section 7.1.2).
    for line in [
        *ended_job_lines(config), *questions, *lines, *broken_detail_lines(stats),
        *request_duration_lines(), *replayed_model_lines(),
    ]:
        terminalreporter.write_line(line)
