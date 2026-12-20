[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Progress signals (Step 11)

November 11, 2026. `progress.py` says what an observation window of a task
established, and how reliably, from records PatchRondo already keeps. It is
the first part of the roadmap's Progress & Stagnation Detection (decision D1
of the [audit](../PHASE_2_5_AUDIT.md)): signals only. As Step 11 left it,
nothing read them; since Step 12 the adaptive policy does, below, and the
signals themselves still decide nothing.

**Two layers.** `observe(task_path, state, workspace, cfg=…, fingerprint=…)`
reads the saved state, the evidence ledger and the fingerprint of the files
(`gitops.fingerprint` with `gitops.READER`, or one the caller already took)
and returns an `Observation`; it writes nothing, takes no lock and starts
nothing. `assess(start, end)` compares two observations and returns an
`Assessment`; it is pure, so the same two observations give the same
assessment. There is no store of its own: no new record, event, key or file.

**An observation** holds typed facts only: the `Boundary` (task, iteration,
phase, fingerprint, attempt IDs given, the last attempt, ledger records read
and the ledger's head hash), each ledger record (ID, own hash, kind, result,
whether the chain trusts it and the ledger counts it, its validity and causes
from `provenance.assess` against the files then, its check, the fingerprint
it names, its criteria), each criterion as `acceptance.judged_now` judges it
against the ledger, each finding's status, owner and the records it was
reported in or rests on, the attempts of the current step (outcome, failure
kind, termination, fingerprints before and after), and the IDs of workflow
events. No agent text, session, PID, path, elapsed time, turn count or token
count is read into it. Each source is `present`, `absent` (never on record:
a task from before it), `unreadable` or, for the ledger, `partial`.

**Window.** Two observations of one task and one iteration, the end not
before the start (`WindowMismatch` otherwise): before and after a call, or
from the start of an iteration to the end of its tests or its review. A
window never mixes tasks or iterations. `Series` holds consecutive windows
of one task and only counts: `streak` (the last windows without verified
progress), `unchanged_files`, `repeated_findings`.

**Applies.** A record proves something about a boundary's files only when
the ledger counts it, its validity is `VALID` against those files, a
fingerprint was taken, and, unless it depends on no files (a decision of the
user, a check by the user recorded as independent), it names that very
fingerprint. Without a fingerprint nothing applies. A ledger at the end that
does not continue the one the start read (another ID or hash in its place, a
record the start trusted that it no longer trusts: a restart, an edit, a
ledger the state no longer anchors) is `LEDGER_DISCONTINUOUS`, and nothing in
it is compared.

**Facts** (`Change`, each with a fixed trust, `TRUST`, and at most one
signal, `SIGNAL_OF`):

| Signal | Facts | Rule |
|---|---|---|
| `VERIFIED_PROGRESS` | `CRITERION_VERIFIED`, `CHECK_FIXED`, `CHECK_ESTABLISHED`, `FINDING_RESOLVED` | A criterion not verified on the files at the start, verified on the files at the end by records that all apply, at least one of them new in the window; a check whose last result that applied at the start was `failed`, whose new result `passed`; a check with no pass on record before, whose new result `passed`; a finding that became `RESOLVED` resting on a record that counts, applies and is positive (`evidence.POSITIVE`: a review is not) |
| `REGRESSION` | `CHECK_REGRESSED`, `CRITERION_REGRESSED` | A check whose last result that applied at the start `passed`, whose new result `failed`; a criterion verified at the start whose new record that applies `failed` it |
| `OBSERVED_ACTIVITY` | `FILES_CHANGED`, `ANSWER_REPORTED`, `REVIEW_RECORDED` | The fingerprints differ, at the boundaries or before and after a call; a developer's call gave its answer (its handoff stays `REPORTED`); a review was validated and recorded |
| `UNKNOWN` | `SNAPSHOT_UNKNOWN`, `SOURCE_UNREADABLE`, `LEDGER_DISCONTINUOUS`, `CHECK_CONTRADICTED`, `CHECK_NOT_CONCLUSIVE`, `ATTEMPT_EFFECTS_UNKNOWN` | No fingerprint at the end; a source unreadable (or the ledger partial) at either boundary; records that count on the same files passed and failed one check; `error`, `blocked` or `timeout`; a call that may still run, or was released or reconciled |
| `NO_VERIFIED_PROGRESS` | every other fact explains it | Given whenever `VERIFIED_PROGRESS` is not; its basis is `UNKNOWN` when the end has no fingerprint or the ledger did not continue |

Facts that give no signal say what did not change or what is known only in
part: `FILES_UNCHANGED`, `VERIFICATION_NOT_RUN`, `CHECK_REPEATED` (passed
before and again), `CHECK_REVERIFIED` (passed again after the earlier pass
went stale: kept, not advanced), `CHECK_FAILING` (failed without a pass that
applied at the start: never a regression), `EVIDENCE_INVALIDATED` (applied
at the start, not at the end: never a regression), `CRITERION_KEPT`,
`CRITERION_LAPSED`, `CRITERION_UNMET`, `REVIEW_UNUSABLE` (a reviewer's call
whose answer could not be used: neither activity nor progress),
`FINDING_NEW`, `FINDING_REPEATED`, `FINDING_AWAITING_VERIFICATION` (an
approval left it out), `FINDING_RESOLUTION_CLAIMED` (`RESOLVED` with no
record that verifies it: `REPORTED`), `CALL_ENDED`, `ATTEMPTS_NOT_ON_RECORD`
(calls whose records left with their step). A criterion or finding source
unreadable at the start is not compared at all.

**Classification.** The first of `REGRESSION`, `VERIFIED_PROGRESS`,
`UNKNOWN`, `OBSERVED_ACTIVITY`, `NO_VERIFIED_PROGRESS` that the window has;
the signals themselves are not exclusive (a developer's call that changed
files before any check is `OBSERVED_ACTIVITY` and `NO_VERIFIED_PROGRESS`).
Each `Indication` names its basis (`VERIFIED`, `OBSERVED` or `UNKNOWN`, the
labels of `continuation.Trust`), the facts that give it, the records,
attempts and findings it rests on, and fixed words for its reliability
(`RELIABILITY`). An `Assessment` also lists the records that apply at the
end, the stale ones with their validity and causes, whether verification
ran, whether the files changed (or that it is not known) and the workflow
events of the window. `dump()` gives IDs, codes and fingerprints cut to 16
characters.

**What it is not.** No signal names stagnation: repeated activity without
verification, repeated fingerprints and repeated findings are counted and
never judged. A `CHANGES_REQUESTED` review is a workflow decision and new
findings are observations, never a regression. An approval is not progress
by itself and does not resolve a finding; the gate stays the one path to
`done`. Elapsed time, turns, tokens, the size of an answer and a provider
call that succeeded are not looked at.

- Tests: `tests/test_progress.py` (the classification on observations
  built as `provenance` judges records, each rule's failure path, windows
  and series, determinism; the adapter on a task run to its approval and a
  developer at its turn limit, observed from inside the run with the
  emulated CLI, a legacy task with a ledger only, corrupt and missing
  sources, unknown usage; nothing written, started or charged; since Step
  12, only `adaptive.py` and `core.py` import the module). 21 mutation
  protections (`progress:`).

# Adaptive decision policy (Step 12)

November 11, 2026. `adaptive.py` turns the progress signals into a course of
the workflow, for a task bound to a policy with `adaptive: true` (schema 2,
`adaptive.threshold_of`), at two points only. It is pure: it reads no file,
starts nothing and writes nothing; `core.py` saves what it returns. A task
without that policy (no `execution` section, `adaptive` off, a schema-1
record) gets no key, no event and no decision of it: `DECIDED` holds.

**Courses** (`adaptive.Course`, not `gate.Action`): `CONTINUE_ALLOWED`,
`PAUSE_STAGNATION`, `PAUSE_REGRESSION`, `DEFER_UNVERIFIED` (progress cannot
be established yet: the workflow goes on and nothing is counted),
`PAUSE_UNCERTAIN`, `NO_ADAPTIVE_ACTION`. A `Ruling` names its course, a
fixed reason (`adaptive.Reason`), the task and iteration, the state of
progress it rests on (`progress.Signal`) with its basis (`VERIFIED`,
`OBSERVED`, `UNKNOWN`), the threshold and count, the iterations of the
count, the records, findings or attempts it rests on, the findings reported
in every window of the count, what each limited budget line has left, and
fixed words of recommendation. `brief()` keeps codes, counts and IDs: no
fingerprint, path, session, PID or agent text.

**Precedence.** Every earlier layer decides first and the policy may only
refuse what they allow, never allow what they refused: the task lock and an
explicit stop; uncertain, released and reconciled attempts and their
reconciliation (Step 09); the frozen policy, settings and permissions; the
call, step and task budgets (Step 05); the ending a continuation may follow
(`execution.FOLLOWED`: quota, timeouts, interruptions, errors are never
followed); quota recovery (`recovery`, untouched); checkpoint and evidence
validity (the brief, the process tree and D4, the environment check, the
gate). Only then the policy.

**A developer's calls in one step.** `execution.next_call` keeps every rule
of Steps 07-10 and their order, and no longer holds the developer to one
continuation (`AUTOMATIC_CONTINUATIONS` is gone). After the budgets admit a
call (`sized_call`), it reads the activity of the step's calls
(`execution.call_activity`: `changed`, `unchanged` or `not_measured`, from
the fingerprints PatchRondo took before and after each call). A step whose
last `IDLE_CALLS` (2) calls each reached the turn limit and left the files
unchanged is not continued (`Declined.IDLE_CALLS`, `PAUSE_STAGNATION` with
basis `OBSERVED`: no verification runs during a step, so this is never
called a verified lack of progress or a regression). Once a continuation was
made, a call whose effect on the files was not measured is not continued
(`FILES_NOT_MEASURED`, `PAUSE_UNCERTAIN`); the first continuation after such
a call is kept, as Step 07 made it (`DEFER_UNVERIFIED`). Files that changed
are `OBSERVED_ACTIVITY`, never verified progress: they only keep a step the
budgets admit from being cut short. The profiles stay upper bounds, never
targets: a standard step makes at most two calls, a deep one three, and a
continuation's limits are lowered to what is left, never raised. The task
pauses with the failure's kind (`max_turns`) and the reason in its message,
as for every declined continuation; `continuation_declined` carries the
ruling (`adaptive`). The reviewer keeps exactly one new review after an
unusable answer (`REVIEW_CONTINUATIONS`, `LIMIT_REACHED`), whatever its
budget; a review that was read is never retried. `continuation_started`
gives `of` as the most continuations the step may make (its call budget less
one, or one new review) and, for the developer, the ruling.

**Windows of iterations.** A window is one iteration. Its start is a
`progress.Baseline` taken once, before the iteration's developer is called
and after evidence that no longer applies was invalidated (`_start_window`),
saved with `development_started`; a Resume never moves it. The baseline
keeps no copy of the ledger: the boundary, the presence of each source, how
many records the start trusted, which records applied to the files then,
the criteria and findings as judged, the attempts that had ended and the
last event ID. `Baseline.restore(end)` rebuilds the start observation from
the records the end still holds, only when the record at the start's last
position carries the start's head hash (the hash chain then fixes every
record before it); otherwise the start is unavailable and nothing earlier
is invented. Just before the review step replaces the developer's step in
the execution record, the developer step's attempts are kept as facts
(`_keep_calls`, saved with `review_started`): without them `assess` would
rightly call those calls `ATTEMPTS_NOT_ON_RECORD`. The end is observed when
the iteration ends without completing: after a review that did not approve
the code, before the next iteration, or when a check by the user failed at
validation (`_end_window`). An iteration that ends approved, blocked or at
`max_iterations` records no window.

**Counting.** `summarize` assesses the window with `progress.assess` and
gives it a cause (`adaptive.Cause`): it is counted (`verified_window`) only
when its start was kept and restored, its end observed, the files
fingerprinted, every source readable, no call's effects unknown, no
records contradict each other, no check was inconclusive, a verification ran
in it and what it verified applies to the files at its end. The count
(`streak`) is the number of counted windows without verified progress since
the last window with verified progress: verified progress sets it to 0 (also
in a window that is not counted, since its facts are verified), a counted
window without it adds one, any other window leaves it as it was. A
restart, a Resume or a reconnecting dashboard never changes it.

**Decision at the end of an iteration** (`decide`, in this order): a
regression (`REGRESSION`: something records showed met on the files at the
start fails on the files now) pauses with `regression`; verified progress
continues; a window not counted continues without counting
(`DEFER_UNVERIFIED`); a count that reached `no_progress_windows` (default 2,
bound with the policy) pauses with `no_progress`; otherwise the workflow
continues. The window, its `progress_window` event (course, reason, count,
threshold, cause, the window's records, findings and unknown facts,
fingerprints cut to 16 characters), the next iteration and the pause are
saved in one write (`ProgressHalted`, `last_error.adaptive`, the
`task_paused` event's `adaptive`): a crash before it leaves the review's
checkpoint, after it the window is never counted twice
(`AdaptiveRecord.recorded` refuses an iteration already recorded). The pause
happens once: a Resume starts the next iteration with the count kept, and
the next counted window without progress pauses again. Neither pause is a
verdict, an approval, a failed criterion or a completion; the review, the
tests and the gate still decide those, and verified progress never marks a
task done.

**The record.** `state["adaptive"]` (`adaptive.AdaptiveRecord`, schema 1):
the task ID, the baseline of the window under way, the kept calls, and each
window in order (iteration, both ends' fingerprints, ledger counts, head
hashes and attempt counts, classification, verified progress and
regression with their records, cause, whether verification ran and the
files changed, new and repeated findings, unknown facts, count). Read
strictly: another task's record, a count that does not follow from its
windows, an unknown field or value and a newer schema are refused. A record
this version cannot read pauses with `adaptive_unreadable` before any
environment check or call, is kept as it was, and a Resume while it still
cannot be read returns the saved state.

- Not done here: no strategy is changed after a pause (Phase 3), no budget,
  model, permission or sandbox is changed, and the Execution Center (Steps
  13-14) does not exist yet. A run did not detect the removal of a task's
  `adaptive` key: its count started again from its next window. Since Step 13
  the execution report said so (`ADAPTIVE_STATE_MISSING`) instead of showing
  a count; since Step 15A the run pauses before any call (see "Adaptive
  state integrity (Step 15A)" below).
- Tests: `tests/test_adaptive.py` (windows built by hand: each cause, the
  count, the threshold, regression, stale and contradictory evidence,
  findings, determinism; a kept start assessed as the start itself; the
  record's strict reading; the developer's calls and the precedence of
  every earlier rule; runs with the emulated CLI: stagnation and Resume,
  regression, validation, legacy tasks, crash before and after the window,
  an unreadable record, quota, timeout, the standard, deep and custom
  budgets, D4 asked for every continuation). Changed to the new rule: the
  deep-profile test of `test_auto_continuation` (two idle calls), one case
  of its `NextCallTests`, the reconciliation test of a continuation carried
  out at a Resume (the standard budget bounds it; it is numbered the step's
  first continuation), the native-resume count of
  `test_sessions` (now `made` and `FILES_NOT_MEASURED`), and the structure tests
  of `test_progress` and `test_execution` (new readers). 17 new mutation
  protections (`adaptive:`, 560 in all), one repointed at the reviewer's bound.

---

[Next · Execution report and dashboard API (Step 13)](reporting.md)
