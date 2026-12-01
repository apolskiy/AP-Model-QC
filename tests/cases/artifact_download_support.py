# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Support code reading each workflow's artifact downloads and uploads, for the cases checking them.

Created: 2026-11-18
Last updated: 2026-12-01

This file contains ``artifact_names``, which reads an artifact name or pattern
as the names it can take, each ``${{ }}`` expression a placeholder and a whole
expression the ``format()`` strings it chooses between; ``fallible_downloads``,
which lists each read without ``continue-on-error: true``;
``unproduced_downloads``, which lists each read naming an artifact no upload
in its workflow, or in a workflow it calls, writes; ``stale_reads``, which lists
each read that can take an earlier attempt's artifact; ``newest_action_problems``,
which lists what keeps the newest-artifact action from downloading the
identifier its lookup named; ``downloads``, which
counts a workflow's reads; ``is_read``, which tells whether a step is one;
``write_declared_band_report``, a band report
whose cases skipped on one declared artifact; and ``workflow_files``, every
workflow in this repository. A read is a step using ``actions/download-artifact``
or ``.github/actions/newest-artifact``.

**Not a test module.** ``pytest.ini`` collects ``mqc_*.py``, so this name sits
outside that pattern deliberately.

Specified by ``docs/design/consumer_ci.md`` sections 3.12.1.3, 3.12.1.5 and 3.12.2.
"""

import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Final

import yaml

from tests.cases.workflow_support import WORKFLOWS, jobs

DOWNLOAD: Final[str] = "actions/download-artifact"
UPLOAD: Final[str] = "actions/upload-artifact"

# THE ONE WAY A WORKFLOW READS AN ARTIFACT, the newest under a name by creation
# time. Design section 3.12.1.5.
NEWEST: Final[str] = "./.github/actions/newest-artifact"
_READS: Final[tuple[str, ...]] = (DOWNLOAD, NEWEST)
_LOOKUP_TOOL: Final[str] = "tools.newest_artifact"

# WHAT AN EXPRESSION READS AS, so two names differing only in what a run
# substitutes compare equal and a name missing a part does not.
PLACEHOLDER: Final[str] = "<expr>"

_EXPRESSION: Final[re.Pattern[str]] = re.compile(r"\$\{\{.*?\}\}", re.DOTALL)
_FORMAT: Final[re.Pattern[str]] = re.compile(r"format\(\s*'([^']*)'")
_ARGUMENT: Final[re.Pattern[str]] = re.compile(r"\{\d+\}")
_LOCAL_WORKFLOW: Final[str] = "./.github/workflows/"


def artifact_names(value: str) -> list[str]:
    """Return the names an artifact name or pattern can take, expressions as placeholders.

    Args:
        value (str): The ``name:`` or ``pattern:`` as the workflow writes it.

    Returns:
        list[str]: One name, or, where the whole value is one expression, each
        ``format()`` string it chooses between, or the placeholder where it
        holds none.
    """
    text = " ".join(str(value).split())
    if _EXPRESSION.fullmatch(text):
        chosen = _FORMAT.findall(text)
        return [_ARGUMENT.sub(PLACEHOLDER, found) for found in chosen] or [PLACEHOLDER]
    return [_EXPRESSION.sub(PLACEHOLDER, text)]


def is_read(entry: dict[str, Any]) -> bool:
    """Return whether a step reads an artifact, by either action.

    Args:
        entry (dict): The step.

    Returns:
        bool: True for a step using ``actions/download-artifact`` or the
        newest-artifact action.
    """
    return str(entry.get("uses", "")).split("@", 1)[0] in _READS


def _steps(
    workflow: dict[str, Any], *actions: str,
) -> list[tuple[str, dict[str, Any]]]:
    """Return each step using one of the actions, with the job holding it.

    Args:
        workflow (dict): The parsed document.
        *actions (str): The actions' names, without their versions.

    Returns:
        list[tuple]: The job name and the step.
    """
    return [
        (name, entry)
        for name, job in jobs(workflow).items()
        for entry in job.get("steps") or []
        if str(entry.get("uses", "")).split("@", 1)[0] in actions
    ]


def newest_action_problems(action: dict[str, Any]) -> list[str]:
    """Return what keeps the newest-artifact action from reading the newest artifact.

    Args:
        action (dict): The parsed ``action.yml``.

    Returns:
        list[str]: Each problem: no step running the lookup tool with an
        ``id``, or no download taking the identifier it names with
        ``merge-multiple: true`` and no ``name`` or ``pattern`` of its own.
    """
    entries = (action.get("runs") or {}).get("steps") or []
    lookups = [str(entry.get("id")) for entry in entries
               if _LOOKUP_TOOL in str(entry.get("run", "")) and entry.get("id")]
    if not lookups:
        return [f"no step with an id runs {_LOOKUP_TOOL}"]
    taken = {f"${{{{ steps.{lookup}.outputs.id }}}}" for lookup in lookups}
    by_identifier = [
        entry for entry in entries
        if str(entry.get("uses", "")).split("@", 1)[0] == DOWNLOAD
        and str((entry.get("with") or {}).get("artifact-ids")) in taken
        and (entry.get("with") or {}).get("merge-multiple") is True
        and not {"name", "pattern"} & set(entry.get("with") or {})
    ]
    return [] if by_identifier else [
        "no download takes the identifier the lookup named, with merge-multiple"
    ]


def downloads(workflow: dict[str, Any]) -> int:
    """Return how many steps in a workflow read an artifact, by either action.

    Args:
        workflow (dict): The parsed document.

    Returns:
        int: The count.
    """
    return len(_steps(workflow, *_READS))


def stale_reads(workflow: dict[str, Any]) -> list[str]:
    """Return each read that can take an earlier attempt's artifact.

    Args:
        workflow (dict): The parsed document.

    Returns:
        list[str]: The job and the step, for each step using
        ``actions/download-artifact`` directly and each newest-artifact step
        reading by ``pattern:`` or naming no artifact.
    """
    stale: list[str] = []
    for job, entry in _steps(workflow, *_READS):
        supplied = entry.get("with") or {}
        named = supplied.get("name") or supplied.get("pattern")
        if str(entry.get("uses")).split("@", 1)[0] == DOWNLOAD:
            stale.append(f"{job} downloads {named} by {DOWNLOAD} directly")
        elif "pattern" in supplied or not supplied.get("name"):
            stale.append(f"{job} reads {named} by pattern or without a name")
    return stale


def fallible_downloads(workflow: dict[str, Any]) -> list[str]:
    """Return each download step that fails its job when the artifact is not found.

    Args:
        workflow (dict): The parsed document.

    Returns:
        list[str]: The job and the artifact, for each step without
        ``continue-on-error: true``.
    """
    fallible: list[str] = []
    for job, entry in _steps(workflow, *_READS):
        if entry.get("continue-on-error") is True:
            continue
        supplied = entry.get("with") or {}
        fallible.append(f"{job} downloads {supplied.get('name') or supplied.get('pattern')}")
    return fallible


def _uploaded(workflow: dict[str, Any], called: dict[str, dict[str, Any]]) -> list[str]:
    """Return every name an upload in the workflow, or in a workflow it calls, writes.

    Args:
        workflow (dict): The parsed document.
        called (dict): Each local workflow by filename, for the jobs that call one.

    Returns:
        list[str]: The names, expressions as placeholders.
    """
    sources = [workflow] + [
        called[str(job.get("uses"))[len(_LOCAL_WORKFLOW):]]
        for job in jobs(workflow).values()
        if str(job.get("uses", "")).startswith(_LOCAL_WORKFLOW)
        and str(job.get("uses"))[len(_LOCAL_WORKFLOW):] in called
    ]
    return [
        name
        for source in sources
        for _, entry in _steps(source, UPLOAD)
        for name in artifact_names(str((entry.get("with") or {}).get("name", "")))
    ]


def unproduced_downloads(
    workflow: dict[str, Any], called: dict[str, dict[str, Any]],
) -> list[str]:
    """Return each download naming an artifact no upload in its workflow writes.

    Args:
        workflow (dict): The parsed document.
        called (dict): Each local workflow by filename, for the jobs that call one.

    Returns:
        list[str]: The job and the name or pattern, for each download a run of
        this workflow could not find.
    """
    uploaded = _uploaded(workflow, called)
    unproduced: list[str] = []
    for job, entry in _steps(workflow, *_READS):
        supplied = entry.get("with") or {}
        if "name" in supplied:
            wanted = artifact_names(str(supplied["name"]))
            missing = [name for name in wanted if name not in uploaded]
        elif "pattern" in supplied:
            wanted = artifact_names(str(supplied["pattern"]))
            missing = [pattern for pattern in wanted
                       if not any(fnmatchcase(name, pattern) for name in uploaded)]
        else:
            missing = []
        unproduced.extend(f"{job} downloads {name}, which no upload writes" for name in missing)
    return unproduced


def write_declared_band_report(directory: Path, kind: str, path: str) -> Path:
    """Write a band's JUnit report whose two cases skipped on one declared artifact.

    Args:
        directory (Path): Where the report goes.
        kind (str): The artifact's kind, such as ``precondition_record``.
        path (str): The artifact's path as it was declared.

    Returns:
        Path: The report written.
    """
    skipped = "".join(
        f'<testcase classname="c" name="MQC_CAS_EVAL_13400{index}_case">'
        f'<properties><property name="mqc_artifact_kind" value="{kind}"/>'
        f'<property name="mqc_artifact_path" value="{path}"/></properties>'
        f'<skipped message="QC_HARNESS_ARTIFACT_MISSING: {kind} {path}, declared '
        f'missing to this run by --missing-artifact"/></testcase>'
        for index in range(2)
    )
    report = directory / "junit_mqc_p0.xml"
    report.write_text(
        '<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" '
        f'tests="2" skipped="2">{skipped}</testsuite></testsuites>',
        encoding="utf-8",
    )
    return report


def workflow_files() -> dict[str, dict[str, Any]]:
    """Return every workflow in this repository, parsed, by filename.

    Returns:
        dict: Filename to its parsed document.
    """
    return {
        path.name: yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in sorted(Path(WORKFLOWS).glob("*.yml"))
    }
