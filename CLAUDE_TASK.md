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
| A run's request timings are committed when asked | `commit_timings` and `collect-request-timings.yml` shipped 2026-12-07 (`consumer_ci.md` section 4.13.5). Done when one dispatched live run with `commit_timings` ticked commits its file to its branch, and one collector run with `commit` ticked commits the missing runs of both repositories, or, if it cannot read the harness's runs, the token it needs is set |
| Re-judging recorded responses in CI | `rejudge-on-dispatch.yml` and `model_running_jobs.md` section 5.1 shipped 2026-12-07 (`consumer_ci.md` section 6.5.7). Done when a first dispatch on one engine, by gemini, passes its calibration check, judges live and leaves its judgements and timings in `rejudged-<engine>-by-gemini`, and those replay `replay -> replay` with no warning on judgements |


## Waiting

| Item | Waiting on |
|---|---|
| Observations above a pair's new count | Ruled 2026-11-05: a live run outside CI updates the observations of a modified or new case, or one made stale by a major harness change; `record_fixture` already retires a pair's observations whose request changed (harness `tier2_execution.md` section 7.14). Observations of an unchanged request are not stale and are kept, except one beyond a first pass that holds, which `115820` reports (`consumer_ci.md` section 6.4.7) |
