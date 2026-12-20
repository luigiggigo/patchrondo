[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Outcomes, budgets and releases (Step 05)

**One mapping of outcomes.** `execution.outcome_of` reads how a call ended
and `execution.termination_of` whether its processes are known to have
stopped; `core._attempt` ends every attempt through them (the earlier
`core._outcome` is gone, `core._termination` only passes on what the
`Launch` saw). The order is: an answer; an interruption (`INTERRUPTED`); a
timeout of the process (`TIMEOUT`); a failure that names its kind, read
through `OUTCOME_OF_KIND` (`max_turns` → `TURN_LIMIT_REACHED`, `quota` →
`QUOTA_EXHAUSTED`, `empty_output`, `invalid_output`, `invalid_review` →
`INVALID_FINAL_OUTPUT`, `agent_error`, `model_unavailable` →
`PROVIDER_ERROR`, …); an error of the system (`system_error`, narrowed to
`PERMISSION_DENIED` for a `PermissionError` through `REFINED`); anything
else `UNKNOWN`. A kind that is not well formed keeps no kind; an engine
pause is never the end of a call. The saved `last_error.kind` and every
pause text are unchanged: the outcome only reads the kind. The adapters stay
the only classifier of provider output, and they decide from the CLI's own
result first (Claude's `error_max_turns` subtype, an `is_error` result)
and from text after that; what the agent printed while it worked is never a
diagnostic. A login or usage diagnostic on the CLI's standard error still
decides over the turn subtype, as before (`providers.OfficialCLI._step`).

Three things stay apart: the CLI's own end (`Termination.EXITED`), a
usable answer (`COMPLETED`: a developer's handoff that is not empty, a
reviewer's answer that `parse_review` reads and that `settle_review` finds
complete) and the end of a phase (the workflow's decision; `done` only
through `_complete`). The review's answer is now read inside its attempt
(`_attempt(..., accept=...)`), so an answer the workflow refuses ends the
attempt `INVALID_FINAL_OUTPUT` with the kind `invalid_review`, never
`COMPLETED`. Missing usage is never an answer either: it stays `UNKNOWN`
and is charged the most the call was allowed.

**Admission.** `ExecutionRecord.new_attempt`, the only place that adds an
attempt, refuses one that its step's budget or the task's cannot take
(`Inadmissible`, from `admission`). A call is asked for what it may use with
the step's frozen `CallLimits` (`call_request`: one provider call, its
timeout in seconds and, for Claude, its turn limit), which is also what it
is charged while it runs. Lines are asked in `ADMISSION_ORDER`: the step's
provider calls, Claude turns and seconds, then the task's provider calls,
Claude turns (when a task budget has them) and seconds; the first that
cannot take the call refuses it. Codex has no turn line. A line with an
unknown charge in it admits nothing (`BudgetLine.allows`). The budgets are
the ones frozen in the record when the step and the task first started: a
Resume, a quota retry, an edited configuration, `execution.enabled: false`
and a refreshed agent setting never raise, lower or resolve them again for
a recorded step, and a call of such a step is always started with the
step's turn limit and timeout, whatever the agent settings say (an adapter
that is not `configurable`, which would never be given them, makes no
recorded call: `configuration`).

A refusal pauses with `budget_exhausted` (`core.BudgetExhausted`):
`last_error.budget` and the `task_paused` event name the scope (`phase` or
`task`), the unit, the limit, what was used, the unknown charges and what
the call asked for; the message says it in words. Nothing is started, no
attempt and no ID are added, nothing is charged, the attempts, the ledger
and the findings are kept, and the phase, the iteration and the gate do not
change. What is read before that only says it earlier (`core._refusal`,
read-only): before the environment check of a run whose next call is a
development or a review (no `codex sandbox` or login probe starts for a
call that would be refused), before a review step begins (the task's budget
asked for the smallest call, `smallest_request`), and at a Resume, which
returns the saved state while the refusal holds (no event, no check, no
call). A budget cannot be amended in this version; a later mechanism may
resume such a task after an authorized adjustment.

A request for tests (`draft_tests`) of a task whose developer step is
recorded was, in Step 05, admitted by the task's budget and run with the
step's limits without being charged; since Step 05.1 it is an attempt of
that step (below).

**Quota recovery.** `recovery.py` stays the only owner of quota retries.
`run_task` passes it the refusal of the step's next call (`refused`): a
quota failure that no budget would let be retried stops the recovery with
`budget_exhausted` instead of planning one (`_decide`), and a saved plan
that a budget now refuses is stopped, never started: a supervisor's retry
does not proceed, and an explicit run goes on to pause with
`budget_exhausted`. The pause of the failure keeps its kind (`quota`), the
counters keep counting, and quota stays apart from `max_turns`, which is
never retried. With the standard profile a step allows two calls: one
failure and one retry; a second failure stops the recovery. A streak ends
(`note_progress`, unchanged) only when the task leaves the step of the
streak or ends: an answer received in the same step shows that the
provider answers again, but ends nothing, and neither the streak nor its end
is read as progress of the task.

**Releases.** `release_attempt` now needs `confirm=True` (`--confirm-stopped`):
PatchRondo cannot verify that a call's processes stopped, and an absent
process file is no proof. It is refused unless the task is paused (a task a
lost run left `running` is resumed first, which pauses it naming the
attempt), unless the state and the record are of the task named, for an ID
that is not an attempt ID, for any attempt but the uncertain one, while the
attempt's folder cannot be read or is not a plain folder, and while a
process file there names a process that may be alive. It ends an attempt
without an end as `UNKNOWN` with the most it was allowed still charged; its
files are never used as an answer and nothing is undone. `attempt_released`
records, in fixed words, the acknowledgement (`processes_stopped`), what was
known before (`no_end` or `unverified`), the process files found, the
outcome and `effects: "unknown"`. Nothing releases an attempt
automatically, and process trees stay unsupervised on native Windows.

- Compatibility: for a task never recorded (no `execution` key, no attempt
  folder) and for a step started before execution was enabled, nothing of
  this applies. In Step 05 disabling execution let the steps that started
  afterwards run unrecorded; Step 05.1 binds the task's policy (below). Saved
  records, IDs, folders and checkpoints are read as they are; nothing is
  migrated.
- Tests: `tests/test_budgets.py` (each budget at its limit, unknown turns,
  idempotent Resume, frozen budgets across configuration changes and
  disabling, refreshed agent settings, adapters, requests for tests, quota
  recovery at and within the boundary, saved plans, uncertain attempts,
  releases), `tests/test_execution.py` (`OutcomeTableTests`,
  `AdmissionTests`), `tests/test_attempts.py` (an unreadable review).

# Budget integrity (Step 05.1)

**A task is bound to its execution policy.** The first recorded step of a
task opens its record with the project's `execution` section as it was then
(`ExecutionRecord.policy`, validated by `execution.bound_policy`, enabled,
at most 20,000 characters of JSON; the record is then saved as schema 2).
Every later step of that task is recorded and resolved from that policy
(`execution.governed`: the project's configuration with the task's own
`execution` section), whatever the project says now: turning the section off,
removing it or choosing another profile applies to tasks recorded
afterwards. Workflow values and agent settings still come from the
configuration in effect and can only narrow a limit. The task's budget is the
one in its record, never opened again, so a Resume never resets what was
consumed. A step whose agent settings were frozen without a step record (a
pause between the two) is recorded when it starts: in a recorded task every
call is an attempt, so such a step never made a call.

A record saved before the binding (schema 1, no policy) is not rewritten. Its
next step uses the project's section while it is enabled, without writing it
into the record; with the section off or missing, the run pauses with
`execution_policy_missing` (`core.ExecutionUnbound`) before anything of the
step is frozen, and a Resume returns the saved state until the section is
on again.

**A lost record is never taken for a task without one.** A state without the
`execution` key whose `runs` folder holds an attempt folder
(`runfiles.attempts`, the folders only a recorded call makes) pauses with
`execution_record_missing` (`core._require_record`), in a run and in a
request for tests, and a Resume returns the saved state while it lasts. A
`runs` folder that cannot be read counts as such a sign. A record that
cannot be read pauses with `execution_unreadable` as before; neither is ever
replaced or followed by a run without a record. A task created and run
without a record, with flat files only, runs as before.

**A request for tests is an attempt.** In a recorded task, `draft_tests`
makes its call through `core._attempt(..., draft=True)` as an attempt of the
developer's step of the iteration (`AttemptRecord.draft`, the folder
`test-draft-KK`; the attempt is saved as schema 2). It is admitted by that
step's budget and the task's before anything starts, saved `STARTING` before
its folder is made (exclusively, past every `test-draft-*` folder of the
iteration: `core._draft_name`, `_make_draft`), charged once, ended with its
outcome and usage, and held while uncertain like any attempt; its journal
events keep `step: "test_draft"` and its `attempt_started` event says
`purpose: "test_draft"`. It is not a new iteration or step, writes no test
result or evidence, and leaves the `tests_disabled` pause, its `last_error`
and the review as they were. With the standard profile a developer step's
two calls are the development and one request. A recorded task whose record
has no developer step of the iteration gets no request (`configuration`),
and a task never recorded asks as before, in a new `test-draft-KK`, without a
record.

**Releases** stay the operator's assertion (`--confirm-stopped`): they prove
no termination, never release a call whose process file names a process
that may be alive, keep an unknown outcome unknown and a timeout a timeout
(the step's status stays `stopped`, never an answer received), keep every
charge, and are recorded in the history. A request for tests lost in a crash
is released the same way.

- Tests: `tests/test_budgets.py` (`BindingTests`, `RequestForTestsTests`,
  `ReleaseMeaningTests`), `tests/test_execution.py` (`SchemaTwoTests`, the
  schema versions in `VersionTests`).

---

[Next · Continuation briefs (Step 06)](continuation.md)
