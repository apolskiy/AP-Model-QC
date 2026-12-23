# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Copy the recordings a live run added or changed into its artifact, listing deletions.

Created: 2026-12-11
Last updated: 2026-12-23

This file contains ``changed_paths``, which asks Git for every file under a
directory the run added or changed and every tracked file it deleted;
``keep``, which copies each added or changed file that exists into a
destination, path kept, and writes each deleted path to ``deleted.txt`` there;
and ``main``, the command line, which exits 0 when the files were kept and 1
when Git could not list them.

``debug-cases-on-demand.yml`` runs it for ``debug_live``'s recordings and
``rejudge-on-dispatch.yml`` for its judgements, from the checkout's root, after
pytest and before the artifact is uploaded. ``evaluate-engine.yml`` runs it in
each live band when the run was dispatched with ``keep_recordings``.

**A deleted file is listed, never copied.** Git counts a deleted tracked file
as modified, so a list of modified files names it, and there is nothing to
copy. ``deleted.txt`` is written only when the run deleted something.

Specified by ``docs/design/consumer_ci.md`` sections 6.5 and 7.9.7.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Final

_ENCODING: Final[str] = "utf-8"
_TIMEOUT_SECONDS: Final[float] = 60.0
DELETED_LIST: Final[str] = "deleted.txt"


def _git_paths(arguments: list[str], root: Path) -> list[str]:
    """Return the paths one ``git ls-files`` call prints.

    Args:
        arguments (list[str]): The arguments after ``git ls-files``.
        root (Path): The checkout to run in.

    Returns:
        list[str]: One path per line, in Git's order.

    Raises:
        ValueError: When Git cannot be run or exits non-zero.
    """
    try:
        done = subprocess.run(["git", "ls-files", *arguments], cwd=root, capture_output=True,
                              text=True, encoding=_ENCODING, check=False,
                              timeout=_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"git ls-files could not be run: {error}") from error
    if done.returncode != 0:
        raise ValueError(f"git ls-files exited {done.returncode}: {done.stderr.strip()[:200]}")
    return [line for line in done.stdout.splitlines() if line]


def changed_paths(root: Path, source: str) -> tuple[list[str], list[str]]:
    """Return what the run added or changed under a directory, and what it deleted.

    Args:
        root (Path): The checkout's root.
        source (str): The directory, relative to the root.

    Returns:
        tuple: The added or changed paths that exist, and the deleted tracked
        paths, each relative to the root.

    Raises:
        ValueError: When Git cannot list them.
    """
    deleted = _git_paths(["--deleted", "--", source], root)
    listed = _git_paths(["--modified", "--others", "--exclude-standard", "--", source], root)
    gone = set(deleted)
    return [path for path in dict.fromkeys(listed) if path not in gone], deleted


def keep(root: Path, source: str, into: Path) -> tuple[int, int]:
    """Copy the added or changed files into a destination and list the deleted ones.

    Args:
        root (Path): The checkout's root.
        source (str): The directory to keep, relative to the root.
        into (Path): The destination; each copy keeps its path below it.

    Returns:
        tuple: How many files were copied and how many were listed as deleted.

    Raises:
        ValueError: When Git cannot list the files.
    """
    kept, deleted = changed_paths(root, source)
    into.mkdir(parents=True, exist_ok=True)
    for path in kept:
        target = into / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / path, target)
    if deleted:
        (into / DELETED_LIST).write_text("".join(f"{path}\n" for path in deleted),
                                         encoding=_ENCODING)
    return len(kept), len(deleted)


def main(argv: list[str]) -> int:
    """Keep what the run recorded.

    Args:
        argv (list[str]): Command line arguments.

    Returns:
        int: ``0`` when the files were kept, ``1`` when Git could not list them.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True,
                        help="The directory to keep, relative to the checkout's root")
    parser.add_argument("--into", type=Path, required=True, help="The destination")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="The checkout's root")
    arguments = parser.parse_args(argv)
    try:
        copied, deleted = keep(arguments.root, arguments.source, arguments.into)
    except ValueError as error:
        print(f"::error::the recordings could not be listed: {error}")
        return 1
    print(f"kept {copied} file(s), {deleted} deleted and listed in {DELETED_LIST}"
          if deleted else f"kept {copied} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
