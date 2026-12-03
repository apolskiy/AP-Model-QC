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
| All four gates green after the move to gemini-4-carbon | Red since 2026-12-02 (runs 47167739597, 47167793290, 47167823272, 47167896248 at `f946841f`): no case failed; gemini skips every graded case on its stale candidate recordings, and claude, grok and openai skip P2-P4 on judgements the argon judge made. Done when the two items below are committed and each gate passes |
| gemini's candidate recordings re-recorded on carbon | Recorded through `debug-cases-on-demand.yml` live, at most 20 cases a run (owner's choice 2026-12-03), and the artifacts committed. `evaluate-engine.yml` keeps no recording, so regression run 46994658662 re-recorded nothing. Waits on the harness's separate judge timeout and per-engine values, so the recording does not time out at 60 s: carbon's slowest reply took 220 s |
| The gemini-judged judgements of claude, grok and openai remade on carbon | Their candidate recordings replayed and judged live by gemini-4-carbon, the judgements committed; calibration record `fb2b55fa` names carbon |
| A full replay per engine | Each engine replays green on the new recordings and judgements |
| Every live run commits its request timings | `records/timings/` backfilled 2026-12-03 (35 runs). Done when `evaluate-engine.yml`, `calibrate-judge.yml` and `debug-cases-on-demand.yml` each run the harness's `tools/extract_request_timings.py` after their bands and commit the file to the branch they ran on, as `calibrate-judge.yml` commits its record |


## Waiting

| Item | Waiting on |
|---|---|
| Observations above a pair's new count | Ruled 2026-11-05: a live run outside CI updates the observations of a modified or new case, or one made stale by a major harness change; `record_fixture` already retires a pair's observations whose request changed (harness `tier2_execution.md` section 7.14). Observations of an unchanged request are not stale and are kept, except one beyond a first pass that holds, which `115820` reports (`consumer_ci.md` section 6.4.7) |
