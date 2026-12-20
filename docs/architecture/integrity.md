[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Adaptive state integrity (Step 15A)

November 22, 2026, the first part of the release hardening. The adaptive
record (`state["adaptive"]`) is the one authority on the count of iterations
without verified progress. Until this step a run read a missing record as a
task that never had one: a task that had paused after two such iterations
was resumed, recorded its next window with a count of 1 and never paused
again, and an older copy of the record was trusted as it was. The record
cannot be rebuilt from the task's other records (they hold no complete
window: lists are bounded, fingerprints shortened, ledger heads absent), so
nothing is rebuilt. What those records can do is show that a count existed,
because they are saved in the same checkpoints as the record.

**The rule** (`adaptive.integrity(state, record, policy_known)`, pure,
called through `core._integrity`, which loads the execution record and
leaves its policy unjudged when that record cannot be read, since the run
pauses for it first). In this order:

| Code | Pause | When |
|---|---|---|
| `ADAPTIVE_RECORD_UNREADABLE` | `adaptive_unreadable` | `adaptive.load` refuses the record (Step 12) |
| `ADAPTIVE_STATE_MISSING` | `adaptive_state_missing` | No record, while a `progress_window` event, a `development_started` naming a window start, or a `no_progress`/`regression` pause (`last_error` or `task_paused`) shows that tracking began; or the task is bound to an adaptive policy and its history cannot be read or is absent |
| `ADAPTIVE_POLICY_MISMATCH` | `adaptive_inconsistent` | A record, while the execution record is missing or not bound to an adaptive policy (non-adaptive or schema 1): records PatchRondo saved never do that |
| `ADAPTIVE_ITERATION_MISMATCH` | `adaptive_inconsistent` | A window of an iteration at or past the task's (a window is recorded in the write that starts the next iteration), or a start of another iteration than the task's current one |
| `ADAPTIVE_WINDOW_DUPLICATED` | `adaptive_inconsistent` | The history records one iteration's `progress_window` more than once |
| `ADAPTIVE_WINDOWS_MISSING` | `adaptive_inconsistent` | A window the history recorded, or of an ended iteration whose start the history names, is not in the record |
| `ADAPTIVE_WINDOWS_CONTRADICTED` | `adaptive_inconsistent` | A window whose count, cause, verified progress, regression or classification differs from its event (only fields the event holds are compared), or that no event recorded |
| `ADAPTIVE_START_INCONSISTENT` | `adaptive_inconsistent` | The history says the current iteration's start was `started` or `kept`, and the record has none; or the kept start names a history event the history does not hold |

Events of another task are not this task's. A record that is present while
the history cannot be read is not judged against it (the record, read
strictly, stays the authority); a record that is missing while the history
of a task bound to an adaptive policy cannot be read is never taken for one
that never existed. The history is read only to refuse: never to count, to
allow a call or to rebuild a window, and no event is added to the loop for
it.

**Window starts named in the history.** For a task bound to an adaptive
policy, `development_started` carries `adaptive_window`: `started` (the
start was taken and kept), `kept` (a Resume found it kept), `unavailable`
(it could not be observed). `_start_window` now keeps the record even when
the observation fails, without a start, so that a task that began tracking
always has one; the window is then not counted (`baseline_unavailable`), as
before. Tasks saved before this step, whose events name no start, are read
as they were.

**Fail closed.** `core._adaptive` raises `AdaptiveIntegrity` (an
`AgentFailure`) with the problem's pause, and `core._failure` saves
`last_error.integrity` (`Integrity.brief`: the code, the iterations
concerned, fixed evidence codes), also in the `task_paused` event. It is
asked at the top of every run, after the uncertain attempts and the
execution record (Steps 04-09, 05.1) and before criteria, the budget
admission, the environment check and any call; again where the window is
started, the developer's calls kept and the window ended; and by a request
for tests. A run that pauses there starts no CLI, makes no continuation
(also one that was due), schedules no quota retry (recovery stops for a
pause that is not `quota`), charges nothing, records no window, keeps the
iteration, criteria and gate, and replaces no record. A Resume while the
same problem holds (same pause, and the same code when one was saved)
returns the saved state: no event, check or call. The check reads no
configuration, so turning the project's section off lifts nothing; a task
stays bound to its adaptive policy (`execution.governed`).

**One answer for the engine, the API and the page.** `core.resume_outlook`
asks `_adaptive_holds` for the three pauses (`waits`), and gains `refuses`:
the integrity pause a run would make before any agent call whatever the
task paused for, in `run_task`'s order (`execution_unreadable`,
`execution_record_missing`, then the adaptive problem; an uncertain attempt
is settled before them and may pause first), and `adaptive`, the problem as
a pause keeps it. The execution report takes its `ADAPTIVE_*` issues from
the same rule (`progress.integrity`, `blocker.integrity`), shows no count
for them, offers no Resume a run would refuse ("A Resume would pause
before any agent call: …"), and no longer marks them release-blocking. The
Execution tab names each code, says that no agent was called and that the
count is unknown, not zero, and keeps the code among the pause's technical
details; the header's Resume stays a secondary button whose confirmation
shows the problem first. The backend decides; the page interprets nothing.

**Crash and Resume.** The record, its window's event, the next iteration and
a pause are saved in one atomic write (`storage.atomic_text`): a write
interrupted at a window's checkpoint leaves the review's checkpoint whole,
and the window is counted once by the next run. A restart or a reconnecting
dashboard changes nothing.

**Reconciliation.** No automatic or manual reconstruction exists, and none
is offered as a button. A future manual one would need the user's explicit
decision under the task lock, a new record whose windows are proved by
records outside `state.json` (the ledger's review records and their hash
chain), never a lower count than any the history recorded, a history event
naming what was decided, and every earlier record kept.

- Not detectable from a task's own state, and not claimed: `state.json` put
  back whole as an older copy of itself (its records agree with each
  other), and a history cut back together with the record it describes. A
  task saved before this step that loses its record within its first
  adaptive iteration (no window yet, so no count to lose) is not detected
  either: its next start is taken again.
- Tests: `tests/test_adaptive_integrity.py` (24): legitimate absence (never
  run, bound at a review step, legacy, not adaptive, schema 1, another
  task's events), records valid at each point of tracking, every code built
  by hand, the check reading the state only; with the emulated CLI, a lost
  record and seven inconsistencies paused before any check or call with
  every record unchanged and idempotent Resumes, the count kept when the
  record is put back and the gate completing, the project's section turned
  off, a record lost before its first window and a start lost from it, a
  task saved before starts were named, starts never observed, every saved
  checkpoint of a run judged sound, verified progress starting the count
  again, an interrupted checkpoint write, a continuation and a quota retry
  that were due, a request for tests; the report and the outlook agreeing
  with the engine for each problem. Hand-built report states and the
  `regression` fixture now save each window's event, as the engine does;
  the `rolled_back` fixture and browser checks of the `execution` scenario.
  22 new mutation protections (`adaptive:`) and two `report:` ones pointed
  at the shared rule (602 in all).

# Execution record integrity (Step 15B.1)

November 22, 2026, the second part of the release hardening. A task that
first started a step while execution was enabled is recorded until it ends
(Step 05.1): its policy and its task budget are in `state["execution"]`,
and a later step that found no record would open a new one with fresh
budgets (section on) or run without any (section off or removed). Step 05.1
refused a task without a record whose `runs` held attempt folders; it did
not look at the history, where every recorded call leaves its events. A
record lost together with its folders therefore made a recorded task a
legacy one, while the execution report, which read `attempt_started`
events, already said `EXECUTION_RECORD_MISSING`.

**The rule** (`execution.record_lost(state, on_disk)`, pure; through
`core._record_lost(path, state)`, which adds what `core._on_disk` finds in
the task's runs). None for a state with a value under `execution` (whether
it can be read is `execution.load`'s to say: `execution_unreadable`).
Otherwise a `Lost` with the codes of what shows that the task had a record,
in this order, and the attempt IDs its history names:

| Code | Shown by |
|---|---|
| `attempt_events` | An event of the task (`task_id` equal to its ID) only a recorded call writes, naming an attempt ID exactly as `execution.attempt_id` writes it: `attempt_started`, `attempt_ended`, `attempt_released`, `attempt_reconciled`, `continuation_started` (`attempt`), `continuation_declined` (`after`) |
| `execution_pauses` | A `task_paused` event whose reason the engine gives only from a readable record: `budget_exhausted` (also a step's first call, before any attempt), `attempt_uncertain`, `attempt_reconciled`, `attempt_folder_exists`, `attempt_limit_reached`, `execution_policy_missing`, `no_progress`, `regression` |
| `progress_windows` | A `progress_window` event with an iteration (only a policy bound in a record has windows) |
| `history_unreadable` | A history that is not a list: it cannot show that the task was never recorded |
| `attempt_folders` | An attempt folder in the runs (`runfiles.attempts`), as Step 05.1 |
| `draft_launch_records` | `runs/iteration-NNN/test-draft-KK/launch.json`: `core._mark` writes launch records for recorded calls only |
| `runs_unreadable` | Runs that could not be looked at (an `OSError`), as Step 05.1 |

Not evidence: ordinary step, test, review, request-for-tests and recovery
events; pauses any task makes; `execution_unreadable` (a value under the
key is not shown to be a record PatchRondo saved) and
`execution_record_missing` (a pause is not the evidence it was made from:
an earlier transient error reading the runs would otherwise hold forever);
events of another task, without a task, or of 0.1; a missing history key;
attempt IDs that are malformed, out of range or not canonical. The history
has no hash chain; its events are trusted as the state that holds them is,
and the rule only refuses, so a forged event can block a task, never open
a budget.

**Where it runs.** `core._require_record` is unchanged in place: in
`run_task` right after `_settle_attempts` (an uncertain attempt needs a
record, so none exists without one) and before `_adaptive`, criteria, the
budget admission, the environment check and any call; in `draft_tests` at
the same point. A manual Resume, the dashboard's Run/Resume (a `patchrondo
run` process), an automatic retry of `recovery.supervise` (after
`recovery.admit`, which plans no budget check without a record) and the
CLI reach it the same way. Continuations (`_continued`, `_next_call`,
`_due`), crash reconciliation and admission load the record and are only
reached after it. The pause is `execution_record_missing` (unchanged kind),
raised as `ExecutionUnbound` with the `Lost`; `core._failure` saves
`last_error.integrity` (`Lost.brief`: `code` `EXECUTION_RECORD_MISSING`,
`evidence`, up to 100 `attempts`), also in the `task_paused` event. No
record, policy or budget is opened; no attempt ID or folder is allocated;
nothing is deleted, moved or rewritten; the iteration, phase, criteria and
gate stay as saved. A Resume while the rule still holds returns the saved
state (no event, check or call).

**One answer for the engine, the API and the page.** `core.resume_outlook`
computes the rule once: `record_missing`, `refuses`
(`execution_record_missing` before the adaptive problem, in `run_task`'s
order), `waits` for that pause, and `lost` (the brief). The execution
report asks `execution.record_lost` on the state even when no outlook is
given (the runs are then what was not checked), sets `record.state`
`missing` and `record.evidence` (a field added within version 1, `[]`
otherwise), keeps the mode `unavailable` and the budgets `unavailable`
with the reason (unknown, not zero, never available in full), keeps
`progress.state` `unavailable` (whether the task had an adaptive policy is
not known; also for a record that cannot be read), reads the
saved diagnosis into `blocker.integrity` (with `attempts`), and offers no
Resume. The Execution tab words each evidence code (`RECORD_EVIDENCE` in
`static/js/tasks.js`), names the calls on record, says that nothing was
started and that the budget is unknown; the header's Resume stays a
secondary button whose confirmation shows the problem first.

**Not detected, and not claimed.** A rollback that removes the execution
record together with every recorded event of the history and every attempt
folder and launch record leaves nothing independent of the state to tell
the task from one never recorded (Step 15A's whole-`state.json` rollback is
the same limit). No reconstruction exists: a future manual one needs the
user's decision under the lock, charges and policy proved outside
`state.json`, never fewer charges than recorded, and its own event.

- Tests: `tests/test_record_integrity.py` (21): the rule on hand-built
  states (legacy events, a value under the key, every recorded event and
  pause, other tasks, invalid IDs, an unreadable history, disk codes, read
  only, bounded); with the emulated CLI, the original vulnerability (the
  record and the attempt folder removed after a recorded developer call,
  the project's section unchanged, off, removed or wider: paused, no call,
  no environment check, no record, idempotent), folders alone, a reviewer
  attempt, a step changed since, earlier iterations with the adaptive
  record kept, an automatic continuation, a recorded request for tests
  found by its launch record or its history, a quota retry, a task never
  recorded with flat logs and a request for tests, a configured task never
  started and a valid record unchanged, a corrupt record, an unreadable
  history; the outlook and the report before and after the pause. The
  `record_missing` fixture and browser checks of the `execution` scenario.
  14 new mutation protections (`record:`), two earlier ones pointed at the
  new code (616 in all).

---

[Next · Stopping a run from the dashboard on native Windows (Step 15B.2)](stop-and-locks.md)
