# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Collects the request timings of live runs already made, from their artifacts.

Created: 2026-12-07
Last updated: 2026-12-13

This file contains ``LIVE_WORKFLOWS``, the workflows of each repository that
send prompts; ``timings_path``, where a run's timings are kept;
``runs_to_collect``, which picks the completed runs since a date whose
timings are not yet kept; ``code_ref_of``, which reads the harness commit a
run's reports carry; ``RunSource`` and ``Collection``, what a run comes from
and what collecting it writes into; ``collect_run``, which writes one run's
timings; ``collect_all``, which does so for every live workflow of both
repositories; and ``main``, the command line
``collect-request-timings.yml`` runs, which downloads each picked run's
artifacts, writes its timings with the harness's
``tools/extract_request_timings.py``, and exits 0, or 4 when a run list
cannot be read.

**A run whose timings are kept is not collected again**, and a run whose
reports hold no timings leaves no file and is reported as ``no timings
recorded``: a replay, a run stopped before its first request, or one made
before its workflow recorded timings. A run whose artifacts are gone is
reported and left: past GitHub's 90 days there is nothing to read.

**This repository's runs go to ``records/timings/``, the harness's to
``records/timings/harness/``**, the harness keeping no result of its own.

Specified by ``docs/design/consumer_ci.md`` section 4.13.5.
"""

import argparse
import json
import logging
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Final, Optional

logger = logging.getLogger(__name__)

MODEL: Final[str] = "model"
HARNESS: Final[str] = "harness"
_ENGINES: Final[tuple[str, ...]] = ("gemini", "openai", "claude", "grok")
LIVE_WORKFLOWS: Final[dict[str, tuple[str, ...]]] = {
    MODEL: (
        *(f"evaluate-{engine}-scheduled.yml" for engine in _ENGINES),
        *(f"evaluate-{engine}-by-claude-on-dispatch.yml" for engine in _ENGINES),
        "calibrate-gemini.yml", "calibrate-claude.yml",
        "debug-cases-on-demand.yml", "rejudge-on-dispatch.yml",
    ),
    HARNESS: ("debug-failures-on-demand.yml", "diagnose-on-demand.yml"),
}

_ENCODING: Final[str] = "utf-8"
_TIMEOUT_SECONDS: Final[int] = 600
_PAGES: Final[int] = 10
_EXIT_DONE: Final[int] = 0
_EXIT_REFUSED: Final[int] = 4

WRITTEN: Final[str] = "written"
NO_TIMINGS: Final[str] = "no timings recorded"
GONE: Final[str] = "artifacts gone"

ListRuns = Callable[[str, str], list[dict[str, Any]]]
Download = Callable[[str, int, Path], bool]
Extract = Callable[[list[str]], int]


def timings_path(root: Path, side: str, run_id: int) -> Path:
    """Return where a run's timings are kept.

    Args:
        root (Path): This repository's root.
        side (str): ``model`` or ``harness``, the repository the run is in.
        run_id (int): The run.

    Returns:
        Path: ``records/timings/<run id>.jsonl``, under ``harness/`` for a
        harness run.
    """
    directory = root / "records" / "timings"
    if side == HARNESS:
        directory = directory / HARNESS
    return directory / f"{run_id}.jsonl"


def runs_to_collect(runs: list[dict[str, Any]], root: Path, side: str,
                    since: Optional[date]) -> list[dict[str, Any]]:
    """Return the completed runs since a date whose timings are not kept.

    Args:
        runs (list[dict]): Workflow runs, each with ``id``, ``status`` and
            ``created_at``.
        root (Path): This repository's root.
        side (str): The repository the runs are in.
        since (Optional[date]): The first day; ``None`` takes every run.

    Returns:
        list[dict]: In run order, oldest first.
    """
    picked = [
        run for run in runs
        if run.get("status") == "completed"
        and (since is None or date.fromisoformat(str(run.get("created_at", ""))[:10]) >= since)
        and not timings_path(root, side, int(run["id"])).exists()
    ]
    return sorted(picked, key=lambda run: int(run["id"]))


def code_ref_of(reports: Path) -> str:
    """Return the harness commit a run's reports carry, or empty.

    Args:
        reports (Path): The run's downloaded artifacts.

    Returns:
        str: The first non-empty top-level ``code_ref`` of any JSON file, as
        the precondition record carries it; empty when none does.
    """
    for path in sorted(reports.rglob("*.json")):
        try:
            content = json.loads(path.read_text(encoding=_ENCODING))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(content, dict) and isinstance(content.get("code_ref"), str) \
                and content["code_ref"]:
            return content["code_ref"]
    return ""


@dataclass(frozen=True)
class RunSource:
    """Where a run comes from.

    Attributes:
        side (str): ``model`` or ``harness``.
        repository (str): ``owner/name``.
        workflow (str): The workflow file the run belongs to.
    """

    side: str
    repository: str
    workflow: str


@dataclass(frozen=True)
class Collection:
    """What a collection writes into and runs.

    Attributes:
        root (Path): This repository's root.
        harness_tool (Path): The harness's ``extract_request_timings.py``.
        download (Download): Downloads a run's artifacts into a directory.
        extract (Extract): Runs the tool with arguments, returning its exit.
    """

    root: Path
    harness_tool: Path
    download: Download
    extract: Extract


def collect_run(run: dict[str, Any], source: RunSource, collection: Collection) -> str:
    """Write one run's timings, and say what happened.

    Args:
        run (dict): The run, with ``id`` and ``head_sha``.
        source (RunSource): Its repository and workflow.
        collection (Collection): Where it is written, and how.

    Returns:
        str: ``written``, ``no timings recorded`` or ``artifacts gone``.

    Raises:
        ValueError: With ``QC_HARNESS_DEPENDENCY_UNMET`` when the tool fails.
    """
    run_id = int(run["id"])
    out = timings_path(collection.root, source.side, run_id)
    with tempfile.TemporaryDirectory() as scratch:
        reports = Path(scratch) / str(run_id)
        if not collection.download(source.repository, run_id, reports) or not reports.is_dir():
            return GONE
        status = collection.extract([
            str(collection.harness_tool), "--reports", str(reports), "--run-id", str(run_id),
            "--workflow", source.workflow, "--code-ref", code_ref_of(reports),
            "--case-ref", str(run.get("head_sha", "")), "--out", str(out),
        ])
    if status != 0:
        raise ValueError(f"QC_HARNESS_DEPENDENCY_UNMET: extracting run {run_id} exited {status}")
    if out.exists() and out.stat().st_size == 0:
        out.unlink()
    return WRITTEN if out.exists() else NO_TIMINGS


def _gh(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Run the ``gh`` client.

    Args:
        arguments (list[str]): Its arguments.

    Returns:
        subprocess.CompletedProcess: The finished process.
    """
    return subprocess.run(["gh", *arguments], capture_output=True, text=True,
                          encoding=_ENCODING, timeout=_TIMEOUT_SECONDS, check=False,
                          stdin=subprocess.DEVNULL)


def list_runs(repository: str, workflow: str) -> list[dict[str, Any]]:
    """Return a workflow's runs, newest first, finished or not.

    Unfiltered: GitHub's ``status=completed`` filter left out a completed run
    (``consumer_ci.md`` section 4.13.5), and ``runs_to_collect`` keeps the
    completed ones.

    Args:
        repository (str): ``owner/name``.
        workflow (str): The workflow file.

    Returns:
        list[dict]: Its runs, at most a thousand.

    Raises:
        ValueError: With ``QC_HARNESS_DEPENDENCY_UNMET`` when the list cannot
            be read.
    """
    runs: list[dict[str, Any]] = []
    for page in range(1, _PAGES + 1):
        path = (f"repos/{repository}/actions/workflows/{workflow}/runs"
                f"?per_page=100&page={page}")
        done = _gh(["api", path])
        if done.returncode != 0:
            raise ValueError(f"QC_HARNESS_DEPENDENCY_UNMET: gh api {path} exited "
                             f"{done.returncode}: {done.stderr.strip()[:200]}")
        listed = json.loads(done.stdout).get("workflow_runs") or []
        runs.extend(listed)
        if len(listed) < 100:
            break
    return runs


def download_run(repository: str, run_id: int, directory: Path) -> bool:
    """Download every artifact a run still has.

    Args:
        repository (str): ``owner/name``.
        run_id (int): The run.
        directory (Path): Where to put them.

    Returns:
        bool: True when anything was downloaded.
    """
    done = _gh(["run", "download", str(run_id), "--repo", repository, "--dir", str(directory)])
    return done.returncode == 0


def run_tool(arguments: list[str]) -> int:
    """Run the harness's extraction tool.

    Args:
        arguments (list[str]): The tool's path, then its arguments.

    Returns:
        int: Its exit status.
    """
    return subprocess.run([sys.executable, *arguments], check=False,
                          timeout=_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL).returncode


def collect_all(lister: ListRuns, repositories: dict[str, str], since: Optional[date],
                collection: Collection) -> Counter[str]:
    """Write the timings of every live run of both repositories not yet kept.

    Args:
        lister (ListRuns): Lists a workflow's runs.
        repositories (dict[str, str]): ``model`` and ``harness`` to ``owner/name``.
        since (Optional[date]): The first day read; ``None`` reads every run.
        collection (Collection): Where the timings are written, and how.

    Returns:
        Counter: How many runs ended each way.

    Raises:
        ValueError: From a run list that cannot be read or a failed extraction.
    """
    outcomes: Counter[str] = Counter()
    for side, workflows in LIVE_WORKFLOWS.items():
        for workflow in workflows:
            source = RunSource(side, repositories[side], workflow)
            for run in runs_to_collect(lister(repositories[side], workflow),
                                       collection.root, side, since):
                outcome = collect_run(run, source, collection)
                outcomes[outcome] += 1
                logger.info("%s run %s: %s", workflow, run["id"], outcome)
    return outcomes


def main(argv: Optional[list[str]] = None, *, lister: ListRuns = list_runs,
         download: Download = download_run, extract: Extract = run_tool) -> int:
    """Collect the timings of every live run whose timings are not kept.

    Args:
        argv (Optional[list]): Arguments, for calling in-process from a case.
        lister (ListRuns): Lists a workflow's runs, replaced in a case.
        download (Download): Downloads a run's artifacts, replaced in a case.
        extract (Extract): Runs the extraction tool, replaced in a case.

    Returns:
        int: ``0`` collected, ``4`` refused when a run list cannot be read or
        the tool fails.
    """
    parser = argparse.ArgumentParser(
        prog="collect-request-timings",
        description="Write the request timings of live runs whose timings are not kept")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--model-repository", required=True, help="owner/name")
    parser.add_argument("--harness-repository", required=True, help="owner/name")
    parser.add_argument("--harness-tool", type=Path, required=True,
                        help="The harness's tools/extract_request_timings.py")
    parser.add_argument("--since", default="", help="YYYY-MM-DD; empty takes every run")
    parsed = parser.parse_args(argv)
    try:
        outcomes = collect_all(
            lister, {MODEL: parsed.model_repository, HARNESS: parsed.harness_repository},
            date.fromisoformat(parsed.since) if parsed.since else None,
            Collection(parsed.root, parsed.harness_tool, download, extract))
    except ValueError as error:
        logger.error("%s; collection stopped", error)
        return _EXIT_REFUSED
    logger.info("%d runs collected: %d %s, %d %s, %d %s", sum(outcomes.values()),
                outcomes[WRITTEN], WRITTEN, outcomes[NO_TIMINGS], NO_TIMINGS,
                outcomes[GONE], GONE)
    return _EXIT_DONE


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
