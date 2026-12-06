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
| All four gates green after the move to gemini-4-carbon | gemini green since run 47587664105 at `e78cae0c`. claude, grok and openai skip P2-P4 on judgements the argon judge made (runs 47587664116, 47587664149, 47587664084): no case failed. Done when the item below is committed and each gate passes |
| The gemini-judged judgements of claude, grok and openai remade on carbon | Their candidate recordings replayed and judged live by gemini-4-carbon from the command line, one engine at a time in batches of 10 (owner's order 2026-12-05: claude, then grok, then openai), the judgements committed; calibration record `fb2b55fa` names carbon. claude and grok done 2026-12-05, 177 judgements each, replay green; openai to go |
| A full replay per engine | Each engine replays green on the new recordings and judgements |
| Every live run commits its request timings | `records/timings/` backfilled 2026-12-03 (35 runs). Done when `evaluate-engine.yml`, `calibrate-judge.yml` and `debug-cases-on-demand.yml` each run the harness's `tools/extract_request_timings.py` after their bands and commit the file to the branch they ran on, as `calibrate-judge.yml` commits its record |


## Waiting

| Item | Waiting on |
|---|---|
| Re-judging recorded responses in CI, and the runbook for it | An option of a manually dispatched run only, never taken by a scheduled run (owner, 2026-12-05): a run that replays an engine's candidate recordings, judges them live and keeps the judgements in its artifact, so an adopter of the demo can remake judgements after a judge change without a local checkout; with `model_running_jobs.md` instructions for the same from the command line. Designed in `consumer_ci.md` section 6.5 first. Held 2026-12-05 until the harness's 504 and timeout work is done |
| Observations above a pair's new count | Ruled 2026-11-05: a live run outside CI updates the observations of a modified or new case, or one made stale by a major harness change; `record_fixture` already retires a pair's observations whose request changed (harness `tier2_execution.md` section 7.14). Observations of an unchanged request are not stale and are kept, except one beyond a first pass that holds, which `115820` reports (`consumer_ci.md` section 6.4.7) |
