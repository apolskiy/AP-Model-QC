# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""A scripted runner and the gate's band calls, for the local replay cases.

Created: 2026-11-30
Last updated: 2026-11-30

This file provides ``scripted_runner``, which stands in for the interpreter
``tools/local_replay.py`` runs, answering pytest and the floor tools from two
scripts and recording each call, and ``gate_bands``, which reads the band jobs
``gate-target.yml`` calls the shared band definition with.

Used by ``mqc_uni_local_replay.py``. Holds no case of its own, so it carries no
identifier.

Specified by ``docs/design/consumer_ci.md`` section 3.12.8.
"""

from typing import Callable

from tests.cases.workflow_support import BAND_ACTION, jobs, load


def scripted_runner(
    pytest_exits: list[int], tool_exits: list[int], calls: list[list[str]],
) -> Callable[[list[str]], int]:
    """Return a runner answering pytest and the floor tools from two scripts, recording each call.

    Args:
        pytest_exits (list[int]): What each pytest run exits with, in order.
        tool_exits (list[int]): What each floor or outcome tool exits with, in order.
        calls (list[list[str]]): Filled with each call's arguments.

    Returns:
        Callable[[list[str]], int]: The runner.
    """
    pytest_left = list(pytest_exits)
    tools_left = list(tool_exits)

    def runner(arguments: list[str]) -> int:
        """Record a call and return the next scripted exit for its kind.

        Args:
            arguments (list[str]): What the interpreter would be given.

        Returns:
            int: The scripted exit code.
        """
        calls.append(list(arguments))
        return (pytest_left if arguments[:2] == ["-m", "pytest"] else tools_left).pop(0)

    return runner


def gate_bands() -> list[tuple[str, str, str, bool]]:
    """Return each band job's band, priority, report and blocking, as gate-target.yml calls them.

    Returns:
        list: One tuple per call of the shared band definition, in job order.
    """
    called = []
    for job in jobs(load("gate-target.yml")).values():
        for entry in job.get("steps") or []:
            if entry.get("uses") == BAND_ACTION:
                given = entry.get("with") or {}
                called.append((
                    str(given["band"]), str(given["priority"]), str(given["report"]),
                    str(given.get("blocking", "false")) == "true",
                ))
    return called
