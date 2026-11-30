# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Run the gate's replay on a local machine, band by band, or a list of cases once.

Created: 2026-11-30
Last updated: 2026-11-30

This file contains ``BANDS``, the gate's three bands; ``band_command`` and
``floor_command``, which build one band's pytest run and its floor exactly as
``.github/actions/band/action.yml`` does; ``run_gate``, which runs the
preconditions and then every band; ``run_debug``, which runs a list of cases
once; and ``main``, the command line.

**Gate mode**, given only ``--engine``, is the sequence ``gate-target.yml``
runs in Actions. The preconditions write their record, each band reads it and
takes the outcomes the band before it carried, and ``tools/band_floor.py``
decides each band, P0 and P1 blocking. The run exits with the worst band's
floor code, and with 3 and no band run when the preconditions fail.

**Debug mode**, given ``--tests-file`` as well, is the debug workflow's replay
job: the named cases run once, with no band and no floor, without their
foundations unless ``--with-prerequisites`` is given, and
``tools/debug_outcome.py`` states what pytest did and supplies the exit code.

Replay only, so nothing is spent. Reports go to ``reports/local_replay/<engine>``
unless ``--out-dir`` names another directory. Run it from the repository root:

    python tools/local_replay.py --engine gemini
    python tools/local_replay.py --engine gemini --tests-file cases.txt

Specified by ``docs/design/consumer_ci.md`` section 3.12.8.
"""

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Callable, Final, NamedTuple, Optional


class Band(NamedTuple):
    """One band, as a band job in ``gate-target.yml`` calls the shared definition.

    Attributes:
        name (str): The band as a reader sees it.
        priority (str): The ``--priority`` expression.
        report (str): The JUnit report's stem.
        blocking (bool): Whether the band is release blocking.
    """

    name: str
    priority: str
    report: str
    blocking: bool


BANDS: Final[tuple[Band, ...]] = (
    Band("P0", "0", "p0", True),
    Band("P1", "1", "p1", True),
    Band("P2-P4", "2,3,4", "p2_p4", False),
)

# THE GRADED LAYERS A BAND SELECTS, as the band definition's pytest step does.
GRADED_MARKERS: Final[str] = "evaluator or tool or sec"

# WHAT A RUN THAT MEASURED NOTHING EXITS WITH, as a failed precondition gate does.
_NOTHING_MEASURED: Final[int] = 3

# LONGER THAN ANY BAND HAS TAKEN, so a hung run ends rather than holding the shell.
_TIMEOUT_SECONDS: Final[int] = 3600

_ROOT: Final[Path] = Path(__file__).resolve().parents[1]

Runner = Callable[[list[str]], int]


def _run_from_root(arguments: list[str]) -> int:
    """Run this interpreter with the arguments from the repository root, output shown as it comes.

    Args:
        arguments (list[str]): What the interpreter is given.

    Returns:
        int: The exit code.
    """
    return subprocess.run(
        [sys.executable, *arguments], cwd=_ROOT, check=False,
        stdin=subprocess.DEVNULL, timeout=_TIMEOUT_SECONDS,
    ).returncode


def _record(out_dir: Path) -> Path:
    """Return where the preconditions write their record.

    Args:
        out_dir (Path): The run's report directory.

    Returns:
        Path: The record's path.
    """
    return out_dir / "preconditions.json"


def _carry(out_dir: Path) -> Path:
    """Return the carrier the bands pass outcomes through.

    Args:
        out_dir (Path): The run's report directory.

    Returns:
        Path: The carrier's path.
    """
    return out_dir / "carry.json"


def _junit(band: Band, out_dir: Path) -> Path:
    """Return a band's JUnit report.

    Args:
        band (Band): The band.
        out_dir (Path): The run's report directory.

    Returns:
        Path: The report's path.
    """
    return out_dir / f"junit_mqc_{band.report}.xml"


def band_command(band: Band, engine: str, out_dir: Path) -> list[str]:
    """Return one band's pytest run, as the band definition's pytest step runs it in the gate.

    Args:
        band (Band): The band.
        engine (str): The candidate engine.
        out_dir (Path): The run's report directory.

    Returns:
        list[str]: The interpreter's arguments.
    """
    return [
        "-m", "pytest", "-m", GRADED_MARKERS,
        "--engine", engine, "--mode", "replay", "--priority", band.priority,
        "--preconditions-record", str(_record(out_dir)),
        "--carry-outcomes", str(_carry(out_dir)),
        f"--junitxml={_junit(band, out_dir)}",
    ]


def floor_command(band: Band, engine: str, out_dir: Path, run_status: int) -> list[str]:
    """Return one band's floor, as the band definition assesses it.

    Args:
        band (Band): The band.
        engine (str): The candidate engine.
        out_dir (Path): The run's report directory.
        run_status (int): What the band's pytest run exited with.

    Returns:
        list[str]: The interpreter's arguments.
    """
    command = ["tools/band_floor.py", str(_junit(band, out_dir)), f"--run-status={run_status}"]
    if band.blocking:
        command += ["--blocking", "--engine", engine]
    return command


def run_gate(engine: str, out_dir: Path, runner: Runner = _run_from_root) -> int:
    """Run the preconditions, then every band with its floor.

    Args:
        engine (str): The candidate engine.
        out_dir (Path): The run's report directory, created when absent.
        runner (Runner): Runs the interpreter with the given arguments.

    Returns:
        int: The worst band's floor code, or 3 with no band run when the
        preconditions fail.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    # THE CARRIER STARTS EMPTY, so an earlier run's outcomes never reach this one.
    _carry(out_dir).unlink(missing_ok=True)

    preconditions = runner([
        "-m", "pytest", "-m", "unit", "--preconditions-record", str(_record(out_dir)),
        f"--junitxml={out_dir / 'junit_mqc_unit.xml'}",
    ])
    if preconditions != 0:
        print(f"{engine}: preconditions exited {preconditions}, so no band ran")
        return _NOTHING_MEASURED

    floors: list[str] = []
    worst = 0
    for band in BANDS:
        run_status = runner(band_command(band, engine, out_dir))
        floor = runner(floor_command(band, engine, out_dir, run_status))
        print(f"Band {band.name}: run exited {run_status}, floor exited {floor}")
        floors.append(f"{band.name} {floor}")
        worst = max(worst, floor)
    print(f"{engine}: preconditions passed; floors {', '.join(floors)}; exit {worst}")
    return worst


def run_debug(
    tests_file: Path, engine: str, out_dir: Path, runner: Runner = _run_from_root, *,
    with_prerequisites: bool = False,
) -> int:
    """Run the listed cases once in replay, then state what pytest did.

    Args:
        tests_file (Path): The list of cases, one per line.
        engine (str): The candidate engine.
        out_dir (Path): The run's report directory, created when absent.
        runner (Runner): Runs the interpreter with the given arguments.
        with_prerequisites (bool): Whether the cases' foundations run first.

    Returns:
        int: ``tools/debug_outcome.py``'s code: 0 when pytest ran, 1 when it stopped.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    junit = out_dir / "junit-debug.xml"
    command = [
        "-m", "pytest", "--tests-file", str(tests_file), "--engine", engine,
        "--mode", "replay", "--judge-on-failure", "--out-dir", str(out_dir),
        f"--junitxml={junit}",
    ]
    if with_prerequisites:
        command.append("--with-prerequisites")
    runner(command)
    return runner(["tools/debug_outcome.py", str(junit)])


def main(argv: Optional[list[str]] = None) -> int:
    """Run the gate's replay, or a list of cases once.

    Args:
        argv (Optional[list[str]]): Command line arguments, the process's when omitted.

    Returns:
        int: Gate mode, the worst band's floor code or 3; debug mode,
        ``tools/debug_outcome.py``'s code.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engine", required=True, help="The candidate engine to replay")
    parser.add_argument("--tests-file", type=Path,
                        help="A list of cases to run once, with no band and no floor")
    parser.add_argument("--with-prerequisites", action="store_true",
                        help="With --tests-file, run the cases' foundations first")
    parser.add_argument("--out-dir", type=Path,
                        help="Where reports go; reports/local_replay/<engine> by default")
    arguments = parser.parse_args(argv)
    if arguments.with_prerequisites and arguments.tests_file is None:
        parser.error("--with-prerequisites applies to --tests-file; the bands carry outcomes")

    out_dir = arguments.out_dir or Path("reports") / "local_replay" / arguments.engine
    out_dir = out_dir if out_dir.is_absolute() else _ROOT / out_dir
    if arguments.tests_file is None:
        return run_gate(arguments.engine, out_dir)
    return run_debug(arguments.tests_file.resolve(), arguments.engine, out_dir,
                     with_prerequisites=arguments.with_prerequisites)


if __name__ == "__main__":
    sys.exit(main())
