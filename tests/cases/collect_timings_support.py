# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Support code standing in for GitHub and the harness tool, for the timings collector's cases.

Created: 2026-12-07
Last updated: 2026-12-07

This file contains ``HARNESS_COMMIT``, the commit a stand-in run's reports
carry; ``listed_run``, one run as the API lists it; ``fake_download``, which
writes a precondition record carrying that commit or finds nothing; and
``fake_extraction``, which writes given content to the ``--out`` it is
handed and records each call.

**``mqc_uni_collect_request_timings.py`` imports it**, in the ``unit``
precondition gate, so no case reaches GitHub or runs the harness's tool.

**Not a test module.** ``pytest.ini`` collects ``mqc_*.py``, so this name
sits outside that pattern deliberately.

Specified by ``docs/design/consumer_ci.md`` section 4.13.5.
"""

import json
from pathlib import Path
from typing import Any, Callable, Final

HARNESS_COMMIT: Final[str] = "a" * 40
_CASE_COMMIT: Final[str] = "b" * 40


def listed_run(run_id: int, created: str = "2026-12-01",
               status: str = "completed") -> dict[str, Any]:
    """Return one run as the API lists it.

    Args:
        run_id (int): The run.
        created (str): Its creation date.
        status (str): Its status.

    Returns:
        dict: ``id``, ``status``, ``created_at`` and ``head_sha``.
    """
    return {"id": run_id, "status": status, "created_at": f"{created}T02:00:00Z",
            "head_sha": _CASE_COMMIT}


def fake_download(available: bool) -> Callable[[str, int, Path], bool]:
    """Return a download that writes a precondition record, or finds nothing.

    Args:
        available (bool): Whether the run's artifacts still exist.

    Returns:
        Callable: The download, writing ``preconditions.json`` carrying
        ``HARNESS_COMMIT`` when available and returning False otherwise.
    """
    def download(_repository: str, _run_id: int, directory: Path) -> bool:
        if not available:
            return False
        directory.mkdir(parents=True)
        (directory / "preconditions.json").write_text(
            json.dumps({"code_ref": HARNESS_COMMIT}), encoding="utf-8")
        return True
    return download


def fake_extraction(content: str, calls: list[list[str]]) -> Callable[[list[str]], int]:
    """Return an extraction that writes given content to its ``--out``.

    Args:
        content (str): What the file holds; empty for a run that sent nothing.
        calls (list): Each call's arguments, appended.

    Returns:
        Callable: The extraction, exiting 0.
    """
    def extract(arguments: list[str]) -> int:
        calls.append(arguments)
        out = Path(arguments[arguments.index("--out") + 1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        return 0
    return extract
