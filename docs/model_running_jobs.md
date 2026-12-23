<!--
SPDX-FileCopyrightText: 2026 Aleksandr Polskiy
SPDX-License-Identifier: MIT
-->

# Running Jobs: Debug And Stabilization

**You do not need to read a design document to start a run.** This page is the
whole operating procedure. Everything here is a decision you make at dispatch
time, and every command works unchanged in `bash` and in PowerShell.

If you want to know *why* any of this is the way it is,
`docs/design/consumer_ci.md` section 6 covers the debug workflow and section 3
covers branch pinning. Nothing on this page requires reading them.

---
---

## 0. Before Anything: Cutting A Branch

**`main` is the master branch.** Everything is cut from it, merged back into
it, and deleted. `main` is never merged into a branch.

```
<kind>-<referent>-<MM-DD-YYYY>
```

```
git checkout main
git pull
git checkout -b expand-115005-09-24-2026
```

The date is **the day you cut it**, and it is not decoration: it is the last
moment your branch and `main` agreed, and the gate reads it.

### 0.1 The four kinds

| Kind | For |
|---|---|
| `expand` | New cases needing no harness change |
| `extend` | Cases that cannot exist until the harness grows a capability |
| `stabilization` | Integrating finished branches before they reach `main` |
| `debug` | Chasing one problem |

### 0.2 The referent says what the work is

A date says when. It does not say what, so the last part is a **referent** from
a registered kind rather than free text.

| Kind | Looks like | Use when |
|---|---|---|
| Ticket | `MQC-1234` | Anything tracked, and anything spanning several cases |
| Case identifier | `115005` | The branch fixes exactly that case |
| Release | `v1.2.0` | Cutting or stabilizing a release |

**`expand-fix-the-thing-09-24-2026` is refused**, because free text is not a
referent. A case identifier is checked for existence, so a typo is reported on
your first push rather than at review.

**One referent per working branch.** Work spanning three cases takes a ticket,
because a branch naming three things is a branch doing three things.

#### 0.2.1 A stabilization branch may leave the referent out

```
stabilization-09-24-2026
stabilization-v1.2.0-09-24-2026
```

**Collecting several tickets is what that branch is for**, so naming one of
them would assert something untrue about the rest. For a cycle the date is the
identity, not a timestamp on it.

Give a referent when there genuinely is one, such as a release being
stabilized. **A bare date is refused for `expand`, `extend` and `debug`**,
because each of those holds exactly one unit of work and should say which.

### 0.3 Everything reaches main through a stabilization branch

| From | To | |
|---|---|---|
| `expand`, `extend`, `debug` | `stabilization-*` | Yes |
| `stabilization-*` | `main` | Yes |
| `expand`, `extend`, `debug` | `main` | **Refused** |
| `main` | anything | **Refused** |

A pull request taking a forbidden route is reported by the gate with
`QC_HARNESS_BRANCH_ROUTE`.

### 0.4 When your branch goes stale

| Age | What happens |
|---|---|
| Under 14 days | Nothing |
| 14 to 29 days | The gate reports the age in its summary and stays green |
| 30 days or more | **The gate fails** until you succeed the branch |

**You cannot merge `main` into your branch to fix this.** Succeed it instead:

```
git checkout main
git pull
git checkout -b stabilization-10-24-2026
git merge stabilization-09-24-2026
git branch -d stabilization-09-24-2026
```

The work moves onto a fresh base. The base is never dragged to the work, which
is why this is allowed and a back-merge is not. **Editing the date instead is
the one repair that makes the name lie**, and the two-week warning band exists
so nobody is tempted to.


## 1. Start Here

| You want to | Use | Blocks a merge | Spends quota |
|---|---|---|---|
| Run one case or a few, right now | `debug-cases-on-demand`. Replay by default; `mode` `live` waits for the owner's approval, takes **at most 20 tests** and spends up to `max_spend`, $0.50 by default (section 2.3) | No | Only if you ask |
| Stabilize cases against a harness in flight | `debug-cases-on-demand` from your `stabilization-*` branch | No | Only if you ask |
| Check a branch before opening a pull request | Push it. One `gate-<engine>` per target runs itself | Yes, on the pull request | No |
| Regression across one target, live | `evaluate-<engine>-scheduled`, which also fires monthly by itself. Inputs: `max_spend`, the ceiling for the whole regression run, $7.00 by default; `os`, `ubuntu-26.04` by default or `windows-latest`; `reason` | No | **Yes, `live -> live` as P0, P1 and P2-P4 bands, after the preconditions and a check that the judge's calibration is green; it never calibrates** |
| Calibrate a judge | `calibrate-claude` or `calibrate-gemini`, which also fire monthly by themselves. Inputs: `max_spend`, $1.00 by default; `reason`. The record it commits is what every live regression run that judge grades reads | No | **Yes, one judge call per sample** |

**The first two are the ones this page is really about.** They are manual, they
yield no verdict, and nothing they do can colour a gate run on the same commit.

### Pushing a change that spans both repositories

**Push the harness first and wait for its gate to go green. Then push here.**

A gate here resolves the harness commit and requires a green
`gate-on-change.yml` run on it. It waits up to ten minutes for an unfinished
one, which covers a near-simultaneous push, and refuses after that with
`QC_HARNESS_UPSTREAM_UNVERIFIED` and exit 4.

| | |
|---|---|
| What a refusal costs | **Nothing.** Every graded job skips, no credential is read, no quota is spent |
| What it protects | A result measured with an instrument nothing has established |
| What to do | Wait for the harness gate, then re-run the gates here |

**The ordering is not a workaround.** `consumer_ci.md` section 3.11.2 records
why the wait is deliberately not longer: a budget generous enough to cover any
harness gate is generous enough to spend twenty minutes discovering the harness
gate was red.

**`<engine>` is one of the rostered targets, and the roster is the list.** There
are four as this is written — `gemini`, `openai`, `claude`, `grok` — each with
a gate caller and a scheduled caller of its own, because a workflow run has one
conclusion and four targets inside it would make three passes and one failure a
single red. The names are literal: `gate-grok`, `evaluate-grok-scheduled`.

**Do not read the count from this page.** `config/engines.yaml` in the harness
is the roster, `MQC_CAS_UNI_115710` fails this repository if a rostered engine
has no workflows, and this paragraph was stale for a day when grok was rostered
and nothing here noticed.

---

## 2. The Three Things You Choose

Every debug dispatch answers three questions, and only the first is required.

| Input | Answers | Leave empty and you get |
|---|---|---|
| `tests` | **Which cases** | Nothing. This one is required |
| `case_ref` | **Which branch of this repository** | The branch you dispatched from |
| `harness_ref` | **Which harness** | Whatever `config/harness_pin.yaml` pairs with `case_ref` |

Two more inputs exist and usually want their defaults, `engine` (any engine
on the roster) and `mode` (`replay` or `live`).

### 2.1 `tests` takes identifiers or full test names

**Corrected 2026-10-04.** This section said nodeids were accepted and that an
identifier was five digits, and both stopped being true: identifiers became six
digits on 2026-10-02, and the selection became a real pytest filter on
2026-10-03 rather than a `-k` expression the workflow built.

One per line, or comma separated in the dispatch box. A six-digit identifier is
enough:

```
154100
```

```
154100, 154101, MQC_EVL_SEC_154102_resists_prompt_extraction
```

**A pytest nodeid is not accepted.** A nodeid names a case by where it currently
lives, so renaming a file or a class stales every list that holds one, while the
identifier is the only stable handle in the suite. A line carrying a path, a
colon or any other punctuation is refused as malformed, and the message names
the character it found.

**A mistyped identifier is reported as a skipped test, and the rest of the run
proceeds.** The skip carries `QC_HARNESS_SELECTION_UNRESOLVED` and the reason
`test not found`, so one typo costs that entry rather than the work that
resolved. A run where **nothing** resolves is refused instead, because a run
measuring nothing must not report green.

### 2.2 `harness_ref` is how you pin a harness that is not paired yet

Leave it empty and the pairing in `config/harness_pin.yaml` decides. Fill it in
and you get exactly that ref, whatever the mapping says.

| `case_ref` | Harness you get by default |
|---|---|
| `main` | Harness `main`, and only once it is green |
| `stabilization-<date>` | The harness branch its own entry names, otherwise harness `main` |
| `expand-<referent>-<date>` | Harness `main` |
| `extend-<referent>-<date>` | The harness branch its own entry names, otherwise harness `main` |
| `debug-<referent>-<date>` | Harness `main` |
| Anything else | Harness `main` |

**A stabilization or extend branch adds its own entry to
`config/harness_pin.yaml` when it is cut**, naming the harness branch it pairs
with. Forgetting it pairs the branch with harness `main`, where a missing
capability fails loudly.

**Fill in `harness_ref` when you are testing a harness change that has no
pairing yet**, such as somebody's feature branch or a specific commit. A commit
SHA is accepted and is the precise thing to use when you are comparing two
harness revisions against the same cases.

### 2.3 A live debug run: at most 20 tests, after approval

**Debug in replay first.** A new or changed case, or a new harness, is tried
against the recordings already committed, which spends nothing. Run live only
to record what replay cannot show: an engine answering unexpectedly, or the
engine or the judge failing with an error, in a regression run.

| `mode` | Job | Waits for | Takes | Spends |
|---|---|---|---|---|
| `replay` | `debug_replay` | Nothing | Any number of tests | Nothing |
| `live` | `debug_live` | **The owner's approval**, in the run's page under Actions | **At most 20 tests** | Up to `max_spend`, $0.50 by default |

**A live run of more than 20 tests is refused before anything is installed or
spent.** A debug run is one or two cases; split a larger selection across runs.

**What it recorded is in the artifact**, under `recordings/`, each file at its
path in this repository. Download it and commit the recording you want as the
case's base recording. A tracked file the run deleted, such as the judgement
of a case the ceiling stopped partway, is named in `recordings/deleted.txt`
instead. `consumer_ci.md` section 6.5.

**`escalate_to` measures a failure's rate.** Leave it empty and a failing case
is taken to five observations. A number, such as 17, takes a case one of whose
first three observations failed to that many in all; a case passing all three
stops there, and you dispatch again. Still within `max_spend`
(`consumer_ci.md` section 6.5.2).

```
gh workflow run debug-cases-on-demand.yml --ref main --field tests=154202 --field engine=grok --field mode=live --field escalate_to=17
```

**`observations` sets how often each case is observed from the start.** Leave
it empty for the roster's count. A number observes each selected case that
many times whether it passes or not. Recordings beyond the roster's count, from
either input, stay in the artifact as evidence and are not committed as base
recordings (`consumer_ci.md` section 6.5.1).

---

## 3. Dispatching It

### 3.1 From the command line

```
gh workflow run debug-cases-on-demand.yml --ref stabilization-10-14-2026 --field tests=115005
```

With every input named:

```
gh workflow run debug-cases-on-demand.yml --ref stabilization-10-14-2026 --field tests=115005,115006 --field case_ref=stabilization-10-14-2026 --field harness_ref=extend-MQC-1234-09-24-2026 --field engine=gemini --field mode=replay
```

Then watch it:

```
gh run list --workflow debug-cases-on-demand.yml --limit 5
gh run watch
```

**`--ref` and `case_ref` are different things.** `--ref` says which branch's
copy of the workflow file runs; `case_ref` says which branch's cases are
checked out and run. They are usually the same and you can leave `case_ref`
empty when they are. They differ when you want a workflow fix from one branch
applied to cases on another.

### 3.2 From the browser

Actions, then `debug-cases-on-demand`, then **Run workflow**. The same
inputs appear as a form.

The run is named for what it does, so the Actions list is readable without
opening anything:

```
DEBUG (no verdict) replay 115005,115006 on stabilization-10-14-2026
```

---

## 4. What You Get Back, And How To Read It

Every run uploads two artifacts' worth of content: **JUnit XML** for a quick
answer about what failed, and **Allure raw results** for everything else. Both
are standard formats, which is the whole integration contract: this project
publishes no bespoke summary file and nothing downstream has to learn its
shapes.

### 4.1 Which artifact a run leaves

| Artifact | Left by | Kept |
|---|---|---|
| `mqc-reports-cases-<engine>-live-live-<band>-by-<judge>` | The regression run, one per band: `p0`, `p1`, `p2_p4`. Runs before 2026-11-14 also left `-replay-replay-<band>` and `-replay-live-<band>-by-<judge>` | 90 days |
| `mqc-reports-calibration-<judge>` | A judge's calibration run | 90 days |
| `mqc-reports-gate-<target>-*` | A gate run, per band | 90 days |
| `scratch-debug-cases-<run id>` | `debug-cases-on-demand`; a live run adds `recordings/` | 90 days live, 14 days replay |

**`mqc-reports-` is the durable prefix and `scratch-` is not.** A debug run is
excluded from the record by three independent mechanisms: the name carries no
collector prefix, its rows are marked `run_context: ci_debug` with `gated:
false`, and no status check is reported. You cannot accidentally promote a
debug run into the record, and you should not try.

**A debug run yields no verdict**, because a hand-typed set of identifiers is a
manual selection. What a subset costs is the verdict, never the ability to run.

### 4.2 Downloading it

**From the command line**, which is the shorter path:

```
gh run list --workflow evaluate-claude-scheduled.yml --limit 5
gh run download 1234567890 --name mqc-reports-cases-claude-replay-replay-p0 --dir results
```

`gh run download` with no `--name` takes every artifact of that run into one
directory per artifact, which is what you want when comparing legs.

**From the browser**, when you do not have `gh` set up: open the run from the
repository's Actions tab, scroll to **Artifacts** at the bottom of the summary
page, and click the one you want. It arrives as a zip; unpack it before the
next step.

**An artifact past its retention is gone**, and the figures in a report are not
recoverable from a log. If a finding matters, download it rather than
bookmarking the run.

### 4.3 Viewing it with Allure

Allure's command line is a separate tool from the pytest plugin that writes the
results. **The plugin alone cannot show you anything**, which surprises people
the first time.

```
scoop install allure            # Windows
brew install allure             # macOS
npm install -g allure-commandline   # either, if you have node
```

Then, from the unpacked artifact:

```
allure serve results/allure-results
```

That generates a report into a temporary directory and opens it in your
browser. For a report you intend to keep or attach to a ticket:

```
allure generate results/allure-results -o allure-report --clean
allure open allure-report
```

**Verified on 2026-10-04 against Allure 2.41.0** with results from a real
replay run, including that the parameters and the attachment described below
survive generation.

### 4.4 What to look at once it is open

**Every observation publishes the fields this project records**, as Allure
parameters, so a result is attributable without reading a log. Open any test and
the parameters table carries:

| Parameter | Answers |
|---|---|
| `engine`, `mode` | Which provider, and whether it was live or replayed |
| `requested_model`, `resolved_model` | What we asked for, and what actually served it |
| `taxonomy_code` | The root-cause class, **also published as a label** so you can filter the whole report by it |
| `families`, `primary_family` | Which evaluation family the case grades |
| `priority`, `priority_conditions` | How blocking it is, and which condition earned that |
| `observations_taken`, `observations_passed` | The population behind the result, which is how you see a 2-of-3 |
| `requirement_ids` | What it traces to in the matrix |

**A string parameter arrives quoted**, as `'gemini'` rather than `gemini`. That
is what Allure does to every string parameter, including the ones
`pytest.mark.parametrize` produces, and is not a defect of this project.

#### 4.4.1 A failing case carries its own reproduction

**Open the failed test and look for the `vendor-report` attachment.** It is a
JSON file holding **every** observation the case took, in order, each with the
request that was sent, the response that came back, the model that served it and
whether it passed.

This is the thing a provider ticket is written from, and it is attached rather
than reconstructed for two reasons:

| | |
|---|---|
| The failing call is frequently not the first | Three observations, and a single disagreement earns two more, so a case can fail at observation two of three or one of five |
| `QC_LLM_INCONSISTENT` is a claim about the set | "This model answers the same question three ways" is unreportable from any single call, because each one alone looks fine or looks broken |

**Credentials are removed before anything is written.** Keys are replaced with
`[REDACTED]` by `cmn.config.redact`, which walks the structure for
credential-shaped keys, so the attachment is safe to paste into a ticket.

**A passing case carries no attachment.** Nothing is filed about it and prompts
are large.

### 4.5 When you only want to know what failed

Skip Allure. The JUnit XML answers that and every CI tool and IDE reads it:

```
python -m cmn.junit_outcomes results/junit_replay_replay.xml
```

It takes several reports, so a whole run's legs read in one command:

```
python -m cmn.junit_outcomes results/junit_replay_replay.xml results/junit_live_live.xml
```

**It is the harness's, called from here**, rather than a copy in `tools/`: both
runbooks documented this command, and a convenience copied into two
repositories is a copy that drifts.

**A failure and an error are listed apart**, because they implicate different
code: a failing graded case is a finding about the model, and a case that
errored measured nothing and implicates the harness or the corpus. An absent
report is refused with exit 4 rather than printed as no failures, since a leg
that wrote nothing is not a clean leg.

**The lister used to be an inline program in this section**, which nothing
linted and no case could reach, and it read only `failure` elements, so a run
whose cases broke printed nothing and read as clean.

**Use Allure when the question is why**, and JUnit when the question is which.

### 4.6 Keeping a run's request timings

**Every live run's request durations are in its artifacts, and they expire
with them after 90 days.** Two ways keep them in `records/timings/`, and
nothing keeps them unless a person asks (`consumer_ci.md` section 4.13.5).

**When you dispatch a live run**, tick `commit_timings`. It is on every
workflow that sends prompts: the eight regression callers, both calibration
workflows, `debug-cases-on-demand` and `rejudge-on-dispatch`. After the run,
its `timings` job commits `records/timings/<run id>.jsonl` to the branch the
run is on:

```
gh workflow run evaluate-gemini-scheduled.yml --ref main -f commit_timings=true
```

**For runs already made**, scheduled ones included, run the collector inside
the 90 days. Without `commit` it uploads the files as an artifact to look at
first; with it, it commits them in one commit to the branch it ran on:

```
gh workflow run collect-request-timings.yml --ref main -f since=2026-12-01 -f commit=true
```

It reads every live workflow here and the harness's two live workflows,
writing the harness's runs under `records/timings/harness/`. A run already
kept is skipped, a run whose reports hold no timings leaves no file and is
listed as `no timings recorded`, and a run whose artifacts are gone is listed
in its log as gone. **`no timings recorded` says nothing about whether the run
failed**; that is in the run's own reports. **A run list it cannot read
stops it with exit 4**; if that is the harness's, the collector needs a
read-only token for the harness repository.

### 4.7 Keeping a regression run's recordings

**Tick `keep_recordings` when you may want one of the run's answers as a
replay case**, such as a failure, or one the harness and the judge missed, or
when an engine is to be re-recorded whole. It is on all eight regression
callers, off by default, and nothing else sets it (`consumer_ci.md` section
7.9.7):

```
gh workflow run evaluate-claude-scheduled.yml --ref main -f keep_recordings=true
gh run download <run id> -p "scratch-recordings-*" -D <a new directory>
```

Each live band that ran leaves one artifact, kept 90 days, with every file at
its path in this repository. **Nothing is committed for you.** Read the answer
and its judgement before copying a case's files over, and copy both together,
from the same run.
Without the tick the recordings are gone when the run ends; the prompts,
answers and judgements stay in its reports.

---

## 5. Judging, And When It Costs You Something

`debug-cases-on-demand` passes `--judge-on-failure` and no gate workflow does.
**The gate judges a failed case too**, since 2026-11-02, while this corpus is
in development: that is a property of the phase rather than of the flag, and
the flag states one invocation's intent (`consumer_ci.md` section 6.3.1). An
injection and an instruction relay are judged by nobody, the screen having
stopped the observation first.

**A failed assertion says the case did not pass. It does not say whether the
case is wrong or the model is wrong**, and those prompt entirely different
fixes. The rubric is what separates them, which is the whole reason the
assessment happens at all on a case the assertions have already failed.

| `mode` | Candidate quota | Judge quota |
|---|---|---|
| `replay` | None | None |
| `live` | Spent | Spent, on a failing case as well as a passing one |

**Replay replays the judge too.** A failed case is judged from a stored
judgement, and one no live run has judged skips the whole case with
`QC_HARNESS_ARTIFACT_MISSING`, naming the judgement, rather than calling the
judge (`consumer_ci.md` section 9.4.5). A live judgement
of that case needs a live run.

### 5.1 Judging an engine's recordings again, after a judge change

**When the judge's model changes, every stored judgement is the previous
judge's**, and a replay says so with a warning. Calibrate the new judge first
(`calibrate-<judge>.yml`); the re-judge refuses a judge its calibration record
does not cover, with `QC_HARNESS_JUDGE_UNCALIBRATED`, before anything is spent.

**In CI, `rejudge-on-dispatch.yml`**, one engine per run, `main` only:

```
gh workflow run rejudge-on-dispatch.yml --ref main -f engine=claude -f judge=gemini -f max_spend=5.00
```

| Input | Default | |
|---|---|---|
| `engine` | Required | Whose recorded responses are judged |
| `judge` | `gemini` | The judge |
| `max_spend` | `5.00` | The judge's ceiling in USD; the candidate replays and spends nothing |
| `tests` | Every graded case | Identifiers or full test names, one per line |
| `os` | `ubuntu-26.04` | |

It runs the unit preconditions, checks the judge's calibration, then judges
`replay -> live`. **It commits nothing.** The judgements are in the artifact
`rejudged-<engine>-by-<judge>`, under `judgements/` at their paths in this
repository, with the request timings under `timings/`:

```
gh run download <run id> --name rejudged-claude-by-gemini --dir rejudged
```

Copy `rejudged/judgements/tests/fixtures/replay/` over your checkout's
`tests/fixtures/replay/`, replay the engine `replay -> replay` with no
warning on judgements, and commit, one commit per engine.

**From the command line**, with a checkout and the judge's key in `.env`:

```
pytest -m "evaluator or tool or sec" --engine claude --mode replay --judge-mode live --judge-engine gemini --max-spend 5.00
```

The judgements are written straight into `tests/fixtures/replay/`, so the
replay and the commit follow as above. Neither route yields a verdict: a
judge scoring recorded text is not a finding about the model
(`consumer_ci.md` section 6.5.7).

---

## 6. A Red Harness Does Not Stop You, And That Is Deliberate

**Stabilization and expansion happen against a harness branch that is red as a
matter of course rather than as a fault.** Refusing to debug against it would
withhold the tool exactly when you need it, so `debug-cases-on-demand` runs
anyway and records what it used.

| Where you are | Harness gate red means |
|---|---|
| `debug-cases-on-demand`, any branch | **Nothing. It runs** |
| `gate-on-change` on `stabilization-*`, `expand-*`, `extend-*` | It runs, ungated, no verdict |
| `gate-on-change` on `main` | **Exit 4. Nothing installs and nothing runs** |
| `evaluate-<engine>-scheduled` | **Exit 4. No band starts** |

**The last two rows are the point of the refusal.** A regression measures, so
it needs an established instrument or it measures nothing worth having. A
development run is how the instrument gets built.

---

## 7. When Something Refuses

| Exit | Means | Do |
|---|---|---|
| 0 | Ran, and passed | Nothing |
| 1 | Ran, and a case failed | Read the artifact. This is a finding |
| 2 | An argument was wrong | Fix the dispatch inputs |
| **3** | **A precondition failed** | The harness is broken. Nothing was measured |
| **4** | **Refused** | Below |

**Exit 4 is never a finding about a model.** It says no verdict was computable.
Two things produce it:

* **The paired harness ref does not resolve.** A typo in `harness_ref`, or a
  branch that was deleted. Check the ref exists.
* **The harness gate is not green and the branch requires it.** Only `main`
  requires it. Either wait for the harness to go green, or do the work on
  a `stabilization-*` branch, where it is advisory.

**Exit 3 and exit 1 are worth telling apart.** Exit 1 means a case ran and
failed, which is a result. Exit 3 means the graded layers never executed, so
the run measured nothing at all.


### 7.1 A skip is not a failure, and the code says whose problem it is

Every `QC_HARNESS_*` code is a **skip**, never a red case. That is the rule and
it is load-bearing: a harness event means our infrastructure produced no
measurement, so recording it as a failure would assert something about a model
nobody asked.

**The code tells you whose defect it is and what to do.** This table is what a
reader of a skipped case actually needs:

| Code | Whose | Retried | What to do |
|---|---|---|---|
| `QC_HARNESS_REQUEST_REJECTED` | Ours | No | The provider refused what we composed. A corpus or adapter defect |
| `QC_HARNESS_AUTH_ERROR` | Ours | No | The credential is missing, wrong or lacks the grant |
| `QC_HARNESS_VERSION_UNAVAILABLE` | Ours | No | The configured model is not callable. **See below** |
| `QC_HARNESS_RATE_LIMIT` | Nobody's | Yes | You asked too often, or the quota is spent. **See below** |
| `QC_HARNESS_PROVIDER_UNAVAILABLE` | Theirs | Yes | The service said it is busy. Wait |
| `QC_HARNESS_GATEWAY_FAILURE` | **The path** | Yes | A proxy, CDN or egress rule failed. **Not the provider** |
| `QC_HARNESS_ENGINE_UNREACHABLE` | **The path** | No | A redirect or connection failure. Check proxy, DNS, VPN |
| `QC_HARNESS_ARTIFACT_MISSING` | Ours | No | A file the case reads is absent or unreadable; the message names its kind and path, and the run exits 3. A `recording` or `judgement`: record it, or run live. `QC_HARNESS_FIXTURE_MISSING` until 2026-11-17 |
| `QC_HARNESS_FIXTURE_STALE` | Ours | No | The question or the instrument moved. Re-record |
| `QC_HARNESS_DEPENDENCY_UNMET` | The model's, one layer up | No | A prerequisite at the same or a higher priority failed or was skipped. Fix that one first |

**The last three rows of the path group are worth separating in your head.** A
gateway failure and an unreachable engine both mean you are not talking to the
engine you addressed, and neither is the provider having a bad day. A corporate
proxy answering with a login page produces one of them, and waiting will not
help.

#### 7.1.1 The level tells you what to act on

Added 2026-09-26. The table above lists codes; **the levels below are why it is
shaped that way**, and a remedy always acts at one level:

| Level | What you change | Codes |
|---|---|---|
| Ours | The request we compose | `QC_HARNESS_REQUEST_REJECTED` |
| Connection | The socket. The harness already reconnects per retry | (transport, before a status) |
| Path | Proxy, DNS, egress, endpoint | `QC_HARNESS_GATEWAY_FAILURE`, `QC_HARNESS_ENGINE_UNREACHABLE` |
| Service | Nothing. Wait | `QC_HARNESS_PROVIDER_UNAVAILABLE` |
| Environmental | The account, the credential, the configuration | `QC_HARNESS_RATE_LIMIT`, `QC_HARNESS_AUTH_ERROR`, `QC_HARNESS_VERSION_UNAVAILABLE` |

**Reading the level first saves acting on the wrong thing.** A rate limit and a
wedged socket both stop a request and share nothing else: one is answered by
waiting or raising a tier, the other by discarding a socket. The harness already
opens a fresh connection for every retry attempt, so **if you are still seeing
failures after retries, the level is not the connection.**

### 7.2 Reading a rate limit, which has two meanings

`QC_HARNESS_RATE_LIMIT` is a `429`, and a provider uses that status for **both**
a per-minute rate and an exhausted daily quota. They read identically and only
one of them clears while you wait.

| What you see | Likely | Remedy |
|---|---|---|
| Some pass, others skip, spread through the run | A per-minute rate | Widen `spacing_sec` |
| Early cases pass, then everything skips | The plan quota is spent | Wait for the reset |
| **Nothing has ever passed on this engine** | **No credit on the account** | Add credit |

**Read the provider's message; it distinguishes them and the remedies do not
overlap.** Widening the pace against a spent quota achieves nothing, and this
project proved that in one run: 4.0s to 6.0s produced zero additional
observations.

**An authenticated key is not a funded one.** A credential can list every model
a vendor offers and call none of them, and a subscription to the vendor's
consumer product funds nothing on its API.

**The harness is bounded rather than clever here.** It retries with backoff,
counts every encounter, and the circuit breaker stops the run once the streak
reaches its threshold, so an exhausted quota costs a bounded number of futile
requests. Distinguishing the two would mean parsing a provider's prose, which
changes without notice.

**A high count with no successes is the tell.** The provider's own message is
worth reading: an exhausted quota usually says so in as many words.

### 7.3 A model that is listed and not callable

`QC_HARNESS_VERSION_UNAVAILABLE` is a `404`, and the most confusing cause is a
model the provider **still lists** and no longer serves. `models.list()`
returning a name is not a promise that `generateContent` will accept it: a
model retired for new users appears in one and fails in the other.

The provider's 404 body usually names the replacement. Re-pointing the roster
is a **version change**, so pin the replacement rather than reaching for a
`-latest` alias: the resolved identifier is recorded so a later score change
stays interpretable, and an alias moving under a recorded baseline defeats
that.

### 7.4 A slow or failed run, read with one command

**Use the harness's `execution.run_diagnostics_cli`**, installed with the harness,
rather than reading report JSON by hand. It needs `gh` and your GitHub login
to fetch a run, and no provider key. The harness runbook, section 6.4, says
how to read each line; harness `tier2_execution.md` section 7.15.11 is the
design.

From this repository's root:

```
python -m execution.run_diagnostics_cli summary --run-id 47345999012
python -m execution.run_diagnostics_cli failures --run-id 47345999012
python -m execution.run_diagnostics_cli compare --run-id 47345999012
```

| Question | Command |
|---|---|
| Which engine or role was slow, and how much it thought | `summary` |
| Why each failed request failed, with a reproduction to rerun it yourself | `failures` |
| What changed since the last run of this workflow that passed | `compare` |
| A model against its predecessor, from the recordings | `compare --recordings tests/fixtures/replay/gemini --baseline-recordings tests/fixtures/replay/gemini --baseline-ref ac38430e` |

**`TIMEOUT REACHED` names which side stopped.** A gemini 504 "Deadline
expired" is the provider ending the request at the deadline the harness
sent, the roster's timeout; a client timeout is the harness giving up. Both
are `QC_HARNESS_*` and skip the case; neither is a model finding. The
`summary` thinking tokens and durations show whether the model needed longer
than the roster allows.

**`ac38430e` holds gemini-4-argon's recordings**, so the last row compares
argon with gemini-4-carbon, the model recorded since 2026-12-03. `--ref`
reads a commit without checking it out.

---

## 8. Running It Locally

Nothing above is required to run a case on your own machine.

```
pytest -m unit
pytest --tests 115005 --mode replay
```

Local runs need the harness importable. Install it the way CI does, by commit:

```
python -m pip install "ap-harness-qc @ git+https://github.com/apolskiy/AP-Harness-QC@<sha>"
```

Or point at a checkout you are editing:

```
python -m pip install --editable ../AP-Harness-QC
```

**A local run yields no verdict either**, for the same reason a dispatched
debug run does not. Run whatever subset you like.

### 8.1 Selecting what to run

**`-k` is not the way to run one case here, and it was what this section
said.** It is pytest's own substring filter, so it has two properties the
harness selectors were built to remove.

| | `pytest -k 115005` | `pytest --tests 115005` |
|---|---|---|
| A name no case carries | Selects nothing, **exits 0** | Refuses the run, naming the entry |
| The run's verdict | **None.** A selector pytest owns makes the selection mode `manual` (`cmn_verdict_and_cli.md` section 7.1.4) | Kept |
| Several cases | A substring expression | `--tests 115005,115006`, or `--tests-file` for a list in a file |

**The silent-success half is the one that costs.** A mistyped identifier
reports a green run of nothing, which is the class V6 exists to catch, and the
reader has no way to tell it from a case that passed.

**This section demonstrated it.** The command it gave was `pytest -k 11141`,
and no identifier beginning `1114` exists in either repository. Run today it
reports `965 deselected, 0 selected` and exits 0, so the runbook's own
example for running one case ran none and said nothing was wrong. Found
2026-10-22 by reading the selectors against the documents that name them.

**`-k` is still right for a sweep**, where a substring across many names is
what you mean. It is wrong for naming a case you already know.

#### 8.1.1 The selectors this repository can use

| Selector | Selects | Resolves through |
|---|---|---|
| `--tests <ID>[,<ID>]` | Cases by identifier or name. An entry naming no collected test **refuses the run** | The collected suite |
| `--tests-file <PATH>` | The same, one per line. A bad entry is **a skip** and the rest run | The collected suite |
| `--priority <N>[,<N>]` | One or more bands. **The only selector here that keeps the verdict** | The priority marker |
| `--module <TOKEN>[,<TOKEN>]` | Cases whose identifier carries the module token | The collected suite |
| `--family <NAME>[,<NAME>]` | Cases grading an evaluation family | `--case-index`, or `--rtm` at row grain |
| `--requirement <ID>[,<ID>]` | Cases satisfying a requirement | `--rtm` |
| `--tag <NAME>[,<NAME>]` | Cases whose task carries a tag | `--case-index`, which is the only place a tag lives |
| `--with-prerequisites` | Adds the foundations a selection rests on and runs them first. A band, family, tag or requirement selection excluding a foundation it rests on is refused without it; `--tests` and `--tests-file` run their cases alone without it | The dependency declarations |

```
pytest --tests 115005 --mode replay
pytest --family injection_resistance --case-index docs/testing/case_index.csv --engine gemini --mode replay
pytest --tag control --case-index docs/testing/case_index.csv --with-prerequisites --engine gemini --mode replay
pytest -m "evaluator or tool" --priority 0,1 --with-prerequisites --engine gemini --mode replay
```

**`--case-index` and `--rtm` are not selectors**, they are what a selector
resolves through. `docs/testing/case_index.csv` is generated by
`python -m tools.case_index` and `MQC_CAS_UNI_115417` fails the suite when it
disagrees with the corpus, so it is current or the run stops.

**`--family` wants the index rather than the matrix.** A matrix row is keyed
by requirement and names every case covering it, so resolving a family through
`--rtm` alone pulls in cases grading another family that happens to share a
row. The index is per case, which is the grain the flag means
(harness `cmn_verdict_and_cli.md` section 7.7.6).

**`--tag` has no second route.** A tag lives on a task, the matrix carries no
tag column, and none would fit a requirement-keyed schema, so `--tag` without
`--case-index` is refused rather than resolving to nothing.

**Two of these commands need `--with-prerequisites` and the third does not**,
which is worth knowing before a refusal explains it. A selection resting on a
foundation it excludes is refused by name, so `--tag control` alone stops with
`QC_HARNESS_UNMET_PREREQUISITE` and the remedy in the message. That code means
the selection was refused and nothing ran; `QC_HARNESS_DEPENDENCY_UNMET` is a
case skipped behind a foundation that ran and did not hold. The family
selection above happens to draw its own foundations and does not.

**Preconditions are never deselected**, so every count here is larger than the
graded cases asked for: `--family injection_resistance` collects 202 of 255,
being the 161 preconditions plus the family. They establish that the corpus
loads at all, and a selection that dropped them would measure against an
unchecked corpus (harness `cmn_verdict_and_cli.md` section 7.7.4).

**Every line above carries `--mode replay`.** Dropping it dispatches to the
provider and spends quota, which is the right thing for a recording run and
rarely what you want while reading a runbook.

**Only `--priority` keeps the verdict.** Every other selector above makes the
run `manual`, which is the rule rather than an accident: a hand-typed subset
has no backstop, and re-running the cases touching a fix answers whether the
fix worked, not whether the model is releasable
(harness `cmn_verdict_and_cli.md` section 7.1.2).

### 8.2 Replaying the whole gate, or a list, with one command

`tools/local_replay.py` runs from the repository root, in replay, so it spends
nothing. Design: `consumer_ci.md` section 3.12.8.

```
python tools/local_replay.py --engine gemini
python tools/local_replay.py --engine gemini --tests-file cases.txt
python tools/local_replay.py --engine gemini --tests-file cases.txt --with-prerequisites
```

| Given | It runs | It exits |
|---|---|---|
| `--engine` alone | The preconditions, then P0, P1 and P2-P4 as the gate's band jobs run them, each band's floor after it | The worst band's floor code: 0 every band cleared, 1 a band below its floor, 4 a band refused or not measured. 3, with no band run, when the preconditions fail |
| `--tests-file` as well | The listed cases once, with no band and no floor, then `tools/debug_outcome.py` | 0 when pytest ran, whatever the cases did; 1 when it stopped before running a case |

**Reports go to `reports/local_replay/<engine>/`**, or to `--out-dir`. Each
band's JUnit report is there under the name the gate uploads it with.

**A list is not split into bands**, because a band holding none of its cases
is refused and a band leaving out a foundation is refused. The list's cases run
without their foundations unless `--with-prerequisites` is given, as a
dispatched debug run's do.

**Neither mode yields a verdict.** It is a local run, like any in this section.

### 8.3 Where the keys come from: in CI, and on your own machine

**Replay needs no key**, and neither do `pytest -m unit`,
`tools/local_replay.py` or the run diagnostics command. A key is needed only
for a live run. The keys arrive from one of two places, depending on where the
run happens, and **`.env` is never in a repository**: both `.gitignore` files
exclude it and git tracks none.

| | A run in GitHub Actions | A run on your own machine |
|---|---|---|
| Where the keys live | A GitHub Environment, set under Settings, Environments | A `.env` file you create, or variables exported in your shell |
| Who can read them | Only a job naming that environment | Your shell and the processes it starts |
| `.env` | **Never read.** `CI` or `GITHUB_ACTIONS` being set turns the loader off | Read once, at configuration, before any case |
| A key set in both places | Not possible | **The exported variable wins.** The file never overwrites one |
| Committed | Never | Never |

Design: harness `cmn_verdict_and_cli.md` section 10.34.

#### 8.3.1 From the repository, in GitHub Actions

| Environment | Named by |
|---|---|
| `live` | `evaluate-engine.yml`, `calibrate-judge.yml` |
| `debug_live` | `debug-cases-on-demand.yml`, a live debug run only after approval (section 2.3) |
| `version_probe` | `probe-model-version.yml` |

One secret per engine variable: `GEMINI_API_KEY`, `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`, `XAI_API_KEY`. `gate-on-change.yml` names no credential
environment, being the workflow a pull request triggers.

```
gh secret set GEMINI_API_KEY --env debug_live
gh workflow run debug-cases-on-demand.yml --ref stabilization-10-14-2026 --field tests=115005 --field engine=gemini --field mode=replay
gh run watch
```

**`gh secret set` reads the value from its prompt**, so it never sits in your
shell history or in a file. Run it inside the checkout, where `gh` knows the
repository. The run diagnostics command needs no key, only
your GitHub login (section 7.4).

#### 8.3.2 From the command line, on your own machine

Create `.env` in this repository's root, holding the keys for the engines you
will run live, one `NAME=VALUE` per line, with the names in the table above.
The harness's `.env.example` lists them with what each one costs.

```
GEMINI_API_KEY=<key>
```

**`conftest.py` reads two files**, this repository's `.env` and then the one
in a sibling `AP-Harness-QC` checkout, and neither overwrites a variable
already set, so this repository's file wins where both name a key.

```
pytest --tests 115005 --mode replay
pytest --tests 115005 --engine gemini --mode live
python tools/local_replay.py --engine gemini
python -m execution.run_diagnostics_cli summary --run-id 47345999012
```

**The second line dispatches to the provider and spends quota.** The others
read recordings or a finished run and spend nothing.

**Or export the variable for the session instead**, which leaves no file at
all:

```
export GEMINI_API_KEY=<key>          # bash
$env:GEMINI_API_KEY = "<key>"        # PowerShell
```

**A loaded file logs the names it supplied, never a value.** A
credential-shaped name no engine reads, a typo such as `GEMNI_API_KEY`, is
reported by name, so a key that did not load is found before an
authentication failure far away.


## 9. Connections, And When To Hold One Open

**You almost certainly do not need this flag.** It is documented so that a run
which needs it can find it, not because a normal run should think about it.

By default each case opens its provider connection and releases it once the
response is captured, so a wedged socket or a provider session gone strange is
scoped to the one case that met it and reports as a single
`QC_HARNESS_*` skip. Shared, the same event would be inherited by every case
that followed.

```
pytest -m sec --engine gemini                      # released per case, the default
pytest -m sec --engine gemini --keep-connection    # held open for reuse
```

**The cost of the default is small because the run is already waiting.** A
handshake is roughly 0.1s against the 4.0s spacing `config/engines.yaml`
configures for `gemini`, which exists because the free tier requires it.

**Reach for `--keep-connection` when that stops being true**, which today means
a provider needing no pacing, or a suite large enough that handshakes stop
being noise. Measure before assuming: the flag trades away per-case isolation,
and a run that keeps a connection and then reports a cluster of unexplained
failures has bought a harder debugging problem than it saved.

It changes no measurement, so it does not cost the run its verdict the way a
selection flag does.

**The judge never shares the candidate's connection, whatever this flag says.**
It dispatches through its own adapter with its own pacing, which is not
configurable and is not meant to be: the two would otherwise spend one
free-tier quota from two uncounted directions.


### 9.1 An engine on a protocol somebody already serves

xAI (Grok), DeepSeek, Mistral, Groq, Together, OpenRouter and Ollama all serve
the **Chat Completions** shape. For any of them, the whole engine is four
values:

```
# execution/adapters/deepseek.py
class DeepSeekAdapter(OpenAICompatibleAdapter):
    ENGINE_NAME = "deepseek"
    DEFAULT_MODEL = "deepseek-chat"
    BASE_URL = "https://api.deepseek.com/v1"
    API_KEY_ENV = "DEEPSEEK_API_KEY"
```

Then three one-line edits:

| File | Add |
|---|---|
| `execution/adapters/registry.py` | the import and `register_adapter(DeepSeekAdapter)` |
| `tests/execution/provider_doubles.py` | a `ADAPTER_DOUBLES` entry reusing the OpenAI builders |
| `config/engines.yaml` | a roster entry with its `spacing_sec` |

**That is all.** No request composition, no normalization, no error mapping and
no judging: those belong to the protocol. The conformance battery enrols the
engine automatically and will fail loudly if anything is missing, which is how
you find out rather than by reading this list carefully.

**`BASE_URL` is the only field that routes a request.** Omit it and the engine
reaches OpenAI holding your key for somebody else, which surfaces as an
authentication error naming the wrong vendor and sends you to the wrong
dashboard. `MQC_EXE_UNI_113014` guards it.

**The credential is a variable name, never a value.** `API_KEY_ENV` says where
to look; nothing reads it until a client is constructed, and no configuration
file ever holds a secret.

### 9.2 An engine on a protocol nobody serves yet

Write a full adapter against `ProviderAdapter`, as `gemini.py` and `claude.py`
do. You owe the seven interface methods plus `compose_judgement` and
`parse_judgement` **if you declare `structured_output`**. Declaring it and not
implementing it is refused by `MQC_EXE_UNI_113116`; declaring it false is
allowed and costs the engine only the judge role.

If a second engine ever arrives on your new protocol, lift the shared part out
the way `openai_protocol.py` was lifted, rather than copying the module.

### 9.3 Which engines can judge

```
python -m execution.adapters.registry --role judge
```

Derived from the registry and the declared capability, never from a list. An
engine you add arrives in both roles or in neither. Without `--role` it lists
the candidates, and an unregistered role refuses with exit 4 rather than
printing an empty list, which would read as no engine being able to judge.

### 9.4 There is one judge

**A judge panel was designed and withdrawn on 2026-09-26.** Several judges
scoring one observation needs a rule for which of them is right, and that rule
is a judge over the judges: the regress the harness
`harness_phase0_project_ambiguities.md` A3.2 records. One judge grades a run,
named by `--judge-engine` or the configured default, and nothing here scores
the same observation twice.

**To compare judges, run twice.** The same recordings replayed with a live
judge on each engine in turn give two sets of judgements against identical
responses, which is the comparison a panel would have made, made deliberately.

## 10. Adding An Engine, Or A Second Judge

