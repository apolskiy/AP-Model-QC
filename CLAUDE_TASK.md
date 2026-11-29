<!--
SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
SPDX-License-Identifier: MIT
-->

# Active Focus

**What is being worked on in this repository right now, and what is waiting.**
Added 2026-11-01. One item per row, each naming what must hold before it is
done, so a session resuming after a reset picks up the work rather than
rediscovering it.

**It is the shortest-lived of the three tracked records, and the division is by
time.**

| Document | Answers |
|---|---|
| `README.md`, `docs/design/consumer_ci.md`, the test plan and `rtm_model.csv` | The architecture, the requirements and their traces |
| `CLAUDE.md` | The directive router, the core directives, the deltas from the harness |
| `CLAUDE_TASK.md` | **What is active now.** Entries are added, worked and removed |
| `CLAUDE_LOG.md` | The permanent development trail: what was found, what it broke, what the injection showed |

**An entry leaves this file when it is done, and its record goes to
`CLAUDE_LOG.md`.** Nothing is kept here for history, so a reader asking what
happened reads the log and a reader asking what is open reads this.

**The harness holds its own**, because each repository's work is its own, which
is the arrangement the two document registers already use.


## In progress

| Item | Done when |
|---|---|
| `tools/local_replay.py`, a full replay from the command line on a local machine, for the demo. Owner's request, 2026-11-29. Prototype `.claude/wip/local_replay_prototype.py.txt`, untracked, run on all four engines 2026-11-29: every band green. The `.txt` suffix keeps the repository's code checks off it, and it carries machine paths, which the tool must not | Design, as a new subsection of `consumer_ci.md` section 3.12, requirement and RTM row, cases `115914` (the tool's band command and band list match `.github/actions/band/action.yml` and `gate-target.yml`) and `115915` (the run exits with the worst band's floor code), injections, then the tool; a how-to in `docs/model_running_jobs.md` section 8; README and CHANGELOG. **Open question for the owner first:** `--tests-file` cannot be passed per band. With the nine 1545xx and 134503 ids (`.claude/wip/nine_cases.txt`), P0 is refused ("resolved no collected test", exit 3) and P2-P4 is refused with `QC_HARNESS_DEPENDENCY_UNMET`. So the tool runs the whole suite only, or runs a list once with `--with-prerequisites` and no floor. Then delete `.claude/wip/` |


## Waiting

| Item | Waiting on |
|---|---|
| The filing sheet of 2026-11-08: gemini `134206` as a warning | Ruled 2026-11-07: nothing is filed until the project is complete, and each ticket is first confirmed to be the model's fault, not the harness's or the case's. claude's `154103` was the case's and is converted (`CLAUDE_LOG.md`, 2026-11-08); `134206` is reviewed and is the model's (`CLAUDE_LOG.md`, 2026-11-09) |
| Observations above a pair's new count | Ruled 2026-11-05: a live run outside CI updates the observations of a modified or new case, or one made stale by a major harness change; `record_fixture` already retires a pair's observations whose request changed (harness `tier2_execution.md` section 7.14). Observations of an unchanged request are not stale and are kept, except one beyond a first pass that holds, which `115820` reports (`consumer_ci.md` section 6.4.7) |
