# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""The lookup naming the artifact created last under a name in this run.

Created: 2026-11-30
Last updated: 2026-11-30

This file contains ``newest``, which names the identifier of the artifact created
last in a listing, the expired dropped and the identifier breaking a tie;
``record``, which writes ``id=<identifier>`` to the step output file and exits
``0``, or exits ``1`` naming the artifact where none is left; and ``main``, the
command line the newest-artifact action runs, which lists the run's artifacts
under the name through ``gh api``. A lookup that fails exits ``1`` too, so the
artifact is not found and nothing stale is read.

Specified by ``docs/design/consumer_ci.md`` section 3.12.1.5.
"""

import argparse
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Final, Optional

logger = logging.getLogger(__name__)

_EXIT_FOUND: Final[int] = 0
_EXIT_NOT_FOUND: Final[int] = 1

_MISSING: Final[str] = "QC_HARNESS_ARTIFACT_MISSING"
_PAGE: Final[int] = 100


def newest(listing: list[dict[str, Any]]) -> Optional[int]:
    """Return the identifier of the artifact created last, the expired dropped.

    Args:
        listing (list): The artifacts under one name, as the API lists them.

    Returns:
        Optional[int]: The identifier, or None where none is left.
    """
    live = [artifact for artifact in listing if not artifact.get("expired")]
    if not live:
        return None
    chosen = max(live, key=lambda artifact: (str(artifact["created_at"]), int(artifact["id"])))
    return int(chosen["id"])


def record(listing: list[dict[str, Any]], name: str, output: Path) -> int:
    """Write the newest artifact's identifier to the step output file.

    Args:
        listing (list): The artifacts under the name.
        name (str): The name, for the message where none is left.
        output (Path): The step output file.

    Returns:
        int: ``0`` having written ``id=<identifier>``, ``1`` where none is left.
    """
    identifier = newest(listing)
    if identifier is None:
        logger.error("%s: no artifact named %s is left in this run", _MISSING, name)
        return _EXIT_NOT_FOUND
    logger.info("The newest artifact named %s is %d", name, identifier)
    with output.open("a", encoding="utf-8") as written:
        written.write(f"id={identifier}\n")
    return _EXIT_FOUND


def _listing(name: str) -> Optional[list[dict[str, Any]]]:
    """Return the run's artifacts under a name, or None where the lookup failed.

    Args:
        name (str): The artifact's name.

    Returns:
        Optional[list]: The artifacts, as the API lists them.
    """
    endpoint = (
        f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/"
        f"{os.environ.get('GITHUB_RUN_ID', '')}/artifacts?name={name}&per_page={_PAGE}"
    )
    try:
        completed = subprocess.run(
            ["gh", "api", endpoint], capture_output=True, text=True, check=False, timeout=120,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.error("%s: the lookup of %s failed: %s", _MISSING, name, error)
        return None
    if completed.returncode != 0:
        logger.error("%s: the lookup of %s failed, gh exited %d: %s",
                     _MISSING, name, completed.returncode, completed.stderr.strip())
        return None
    return list(json.loads(completed.stdout).get("artifacts") or [])


def main(argv: Optional[list[str]] = None) -> int:
    """Name the newest artifact under a name in this run, for the download after.

    Args:
        argv (Optional[list]): Arguments, for calling in-process.

    Returns:
        int: ``0`` having named one, ``1`` where none is left or the lookup failed.
    """
    parser = argparse.ArgumentParser(
        prog="newest-artifact",
        description="Name the artifact created last under a name in this run",
    )
    parser.add_argument("--name", required=True, help="The artifact's name")
    parser.add_argument("--output", type=Path, required=True,
                        help="Where to append id=<identifier>, the step output file")
    parsed = parser.parse_args(argv)
    listing = _listing(parsed.name)
    if listing is None:
        return _EXIT_NOT_FOUND
    return record(listing, parsed.name, parsed.output)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
