# SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
# SPDX-License-Identifier: MIT
"""Whether a calibration run calibrates, decided from the judge's committed record.

Created: 2026-12-01
Last updated: 2026-12-01

This file contains ``calibration_due``, which returns whether a run should
calibrate its judge and why, and ``main``, the command line the calibration
workflow's ``due`` job runs. ``FRESH_DAYS`` is the age under which a scheduled
run leaves a record that still holds.

**A dispatch always calibrates**, whether a person or the probe sent it. A
scheduled run calibrates unless the record at the branch's head parses, names
this judge, carries the checkout's samples digest, records every family held,
and was recorded fewer than ``FRESH_DAYS`` days before today in UTC. ``main``
writes ``due=true`` or ``due=false`` to the step's output file, states the
reason on the run summary, and exits 0 either way: the decision is not a
failure.

Specified by ``docs/design/consumer_ci.md`` section 7.4.5.1.
"""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Final, Optional

from cmn.calibration_record import CalibrationRecord, read_calibration_record
from cmn.project_clock import project_today

from tests.cases.calibration_support import samples_digest

FRESH_DAYS: Final[int] = 7
_SCHEDULE: Final[str] = "schedule"


def calibration_due(event: str, record: Optional[CalibrationRecord], judge: str,
                    digest: str, today: date) -> tuple[bool, str]:
    """Return whether a run calibrates its judge, and the reason.

    Args:
        event (str): The event that started the run.
        record (Optional[CalibrationRecord]): The judge's committed record,
            None where there is none.
        judge (str): The judge this run calibrates.
        digest (str): The samples digest of the checkout.
        today (date): Today, in UTC.

    Returns:
        tuple[bool, str]: True where the run calibrates, and why it does or
        does not.
    """
    if event != _SCHEDULE:
        return True, f"started by {event}, and a dispatch always calibrates"
    if record is None:
        return True, f"no calibration record of {judge}"
    unheld = _unheld(record, judge, digest)
    if unheld:
        return True, unheld
    try:
        recorded = date.fromisoformat(str(record.recorded))
    except ValueError:
        return True, f"the record's date {record.recorded!r} does not read as a date"
    age = (today - recorded).days
    if not 0 <= age < FRESH_DAYS:
        return True, f"the record of {recorded} is {age} days old on {today}"
    return False, (f"the record of {judge} from {recorded} holds and is {age} day(s) old; "
                   f"a scheduled run calibrates from {recorded + timedelta(days=FRESH_DAYS)}")


def _unheld(record: CalibrationRecord, judge: str, digest: str) -> str:
    """Return why a record cannot stand for this judge and these samples, or nothing.

    Args:
        record (CalibrationRecord): The judge's committed record.
        judge (str): The judge this run calibrates.
        digest (str): The samples digest of the checkout.

    Returns:
        str: The reason, empty where the record names this judge and these
        samples and every family held.
    """
    if record.judge_engine != judge:
        return f"the record is of {record.judge_engine}, not {judge}"
    if record.samples_digest != digest:
        return f"the record names samples {record.samples_digest}, the checkout {digest}"
    failed = sorted(name for name, entry in record.families.items() if not entry.get("held"))
    if failed or not record.families:
        return f"the record holds no passing calibration of {', '.join(failed) or 'any family'}"
    return ""


def main(argv: Optional[list[str]] = None) -> int:
    """Decide whether this run calibrates, and write the decision for the workflow.

    Args:
        argv (Optional[list[str]]): Arguments, ``sys.argv`` where None.

    Returns:
        int: 0, the decision being written rather than signalled.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--judge", required=True)
    parser.add_argument("--event", required=True)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="The step output file")
    parser.add_argument("--summary", type=Path, help="The run summary file")
    parser.add_argument("--today", type=date.fromisoformat, help="Today, UTC, for a test")
    arguments = parser.parse_args(argv)
    try:
        record = read_calibration_record(arguments.record)
        due, reason = calibration_due(arguments.event, record, arguments.judge,
                                      samples_digest(), arguments.today or project_today())
    except ValueError as error:
        due, reason = True, f"the record does not read: {error}"
    line = f"calibrate {arguments.judge}: {'due' if due else 'not due'}, {reason}"
    print(line)
    if arguments.output:
        with arguments.output.open("a", encoding="utf-8") as output:
            output.write(f"due={'true' if due else 'false'}\n")
    if arguments.summary:
        with arguments.summary.open("a", encoding="utf-8") as summary:
            summary.write(f"## {line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
