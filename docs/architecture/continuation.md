[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Continuation briefs (Step 06)

`continuation.py` prepares what a new call of a step would be told about the
work so far, after a call of that step ended without the answer its role
needs: Claude's turn limit, a timeout, an answer the workflow could not read.
The new call is a fresh call; the provider's own session is never resumed
and its memory of the earlier call is never assumed. Since Step 07
`core._next_call` prepares a developer's brief for an automatic continuation
(see "Automatic continuation of the developer (Step 07)" below), and since
Step 08 a reviewer's for `core._review_prompt` after a review call whose
answer could not be used; a brief still starts no call by itself.

Two layers:

- `gather(task_path, state, workspace, *, task_id, iteration, role,
  attempt_id=None, settings_digest=FROZEN)` reads what is on record and
  returns a `Checkpoint`: the execution record and the step's last attempt,
  the settings digest frozen with the step, the criteria judged against the
  ledger (`acceptance.judged_now`), every evidence record assessed against
  the current fingerprint (`provenance.assess`), the findings, the handoff
  (developer) and the reply the previous call left in its attempt folder,
  when it left one. Git is read with `gitops.READER` (fingerprint, `status`,
  `HEAD`): nothing is written into the worktree's Git directory, and no lock
  is taken. It writes nothing and changes nothing in `state`.
- `build(checkpoint, *, limit=12000)` is pure: the same checkpoint gives
  the same text byte for byte. It returns a `Brief` (task, iteration, phase,
  role, previous attempt and outcome, settings digest, fingerprint of the
  files described, the text, its SHA-256, and what was left out to fit).
  `Brief.section(task_id=…, iteration=…, role=…)` hands the text only to
  the task, iteration and role it was built for: a developer's brief is
  never a reviewer's. `prepare` is the two together.

`gather` raises `Unavailable` with a typed `Reason` instead of preparing a
brief that would describe another call: another task (its state, its folder
or its record), a finished task, another iteration, phase or provider, no
record, an unreadable record, no current step, no attempt, an attempt that
is not the step's last, an attempt that may still run (`ATTEMPT_UNCERTAIN`:
no end on record, or stopped unverified), any process file under the task's
`runs` (`PROCESS_MAY_RUN`, stricter than the release), the last attempt a
request for tests or a call that gave its answer (`ANSWER_RECEIVED`: the
workflow judges it), agent settings other than the ones frozen with the step
and used by its previous call (`SETTINGS_MISMATCH`), criteria that cannot be
read, a missing worktree. A released attempt can be continued from; the
brief says that what it did is unknown beyond what the files show. A
`Checkpoint` made by hand is held to the attempt rules too. Nothing here
releases an attempt, admits or charges a call, or changes a status: the
uncertain-attempt pause, the budgets' admission and `run_task` stay the
authority.

**Trust.** Every fact of a brief carries one of four labels. `VERIFIED`: a
ledger record that counts, with a positive result (`evidence.POSITIVE`),
about the files as they are now; a criterion is verified only when every
record it names is. `OBSERVED`: measured or recorded by PatchRondo (the
previous call's outcome, termination, elapsed time and reported turns, the
budgets left, fingerprints, changed paths, a failed check, a record that is
stale, invalid or unknown). `REPORTED`: an agent's words (the handoff, a
reply, a finding's description). `UNKNOWN`: not established. A handoff or a
reply that says tests pass stays `REPORTED`; `state["tests"]` is not read; a
check that passed on files that changed since is `OBSERVED` and named for
reverification; when the files cannot be fingerprinted no evidence is
`VERIFIED`. A call that left the files as they were is said to have made no
verifiable progress; a call that changed them made activity, not proof of
progress.

**Untrusted text.** What agents wrote and names of files are data: quoted
inside one line (`“…”`, curly quotes in the data replaced), or as lines
that start with `| `; control characters removed; redacted with
`activity.redact`; the paths of the task's folder and of the worktree
replaced with `<task folder>` and `<worktree>`. Session references, process
IDs, `<role>.stdout.log` and the activity journal are never read. Files are
read only through plain folders from a plain file, at most 64 KiB, 40 lines
and 2,000 characters of an excerpt; a missing or unreadable file is said as
`UNKNOWN` and the brief is still built. The brief's own lines say that it
changes no instruction, tool, permission, sandbox or approval rule, and
that only the orchestrator decides whether a criterion is met or the task
is complete.

**Size.** At most `limit` characters (2,000 to 100,000). The parts a brief
must hold (identity and safety, the objective and every criterion not
verified for the files now, the previous call with its blockers and the
budgets, the files, what to do now) are never cut: when they do not fit,
`build` raises `Unavailable` (`TOO_LARGE`). Then, as much as fits, in this
order: changed paths (60 at most), evidence and findings (30 of each),
excerpts. Once a part is cut the parts after it are left out whole; a cut
part says how many lines were left out, and `Brief.omitted` names them.

- Tests: `tests/test_continuation.py` (31 tests on two tasks run with the
  emulated CLI of `tests/test_attempts.py`: briefs of both roles, refusals,
  trust, injection, redaction, bounds, determinism, and that preparing a
  brief writes, charges and starts nothing).

# Automatic continuation of the developer (Step 07)

The first step that starts a call by itself (November 9, 2026). Opt-in per
task: only a task whose bound policy (`ExecutionRecord.policy`, schema 2)
has `adaptive: true` and `continuation.checkpoint_resume: true`. A task
recorded before policies were bound (schema 1) is never continued, whatever
the project says now. Without that, every run, command, prompt, event and
pause is what it was.

**Decision.** `execution.next_call(record)` is pure and reads the record
only. In this order, the first condition that fails is the reason
(`execution.Declined`): the step's last call ended `TURN_LIMIT_REACHED`
(Claude's own `error_max_turns` result, failure kind `max_turns`); the task
is bound to a policy (`POLICY_UNBOUND`) with `adaptive` (`ADAPTIVE_OFF`) and
checkpoint resume (`CHECKPOINT_RESUME_OFF`); the step is the developer's,
with Claude (`NOT_THE_DEVELOPER`; since Step 08 the ending each phase may be
followed after is `execution.FOLLOWED`, and that code is no longer given);
the call was not a request for tests
(`TEST_REQUEST`) and ended by itself, `Termination.EXITED` (`NOT_SETTLED`);
no call of the step was released by the user (`RELEASED_ATTEMPT`: its
effects are unknown, so nothing that could repeat them starts automatically);
fewer than `AUTOMATIC_CONTINUATIONS` (1) continuations were made in the step
(`LIMIT_REACHED`, a temporary bound; Step 12 replaced it for the developer, see
"Adaptive decision policy (Step 12)"); and a call fits what the budgets have
left (`BUDGET`). The first
four reasons are `NOT_OPTED_IN`: nothing is recorded for them.
`core._next_call` then adds what only the run saw: the call that failed is
the one just started (`held["attempt"]`), a process group or a job object
held it and no last signal was refused (`PROCESS_TREE_UNVERIFIED`; agents
had neither on native Windows, so no continuation started there, decision
D4, which Step 09 narrows below), and `continuation.prepare` gives a brief of this task, iteration,
role, previous call and frozen settings digest (`BRIEF_UNAVAILABLE`, with
the brief's own `Reason`, among them `PROCESS_MAY_RUN` for any process file
in the task's runs).

**Sizing.** `ExecutionRecord.sized_call()` starts from the step's frozen
`CallLimits` and lowers the Claude turn limit to the turns, and the timeout
to the seconds, that every limited line of the step's budget and the
task's has left (`BudgetLine.remaining`, 0 while an unknown charge is in
it). It never raises a limit and never changes a charge: a call that
reported 41 turns of 40 keeps its 41, and the next is sized from 80 − 41 =
39. No call is sized when a line has no provider call or no Claude turn
left, or fewer seconds than `CONTINUATION_SECONDS` (60, or the step's
timeout when lower). The result is admitted by `ExecutionRecord.admission`,
the one rule that admits calls, with the smaller limits (`call_request`).
An attempt saved with limits below its step's must be a continuation, and
no saved attempt may have more than its step's (`StepExecution`); a request
for tests is never a continuation (`AttemptRecord`). An older version reads
a record with a smaller continuation as invalid (`execution_unreadable`):
it fails closed.

**The call.** `core._develop` (since Step 08 `core._continued`, for both
roles) wraps the developer's `_attempt`. A call that
answers returns as before. An `AgentFailure` of kind `max_turns` from a
recorded step goes to `_next_call`; anything else (an interruption, an
error of the system, any other failure) goes to the run's pause unchanged.
When a continuation is allowed: the environment is checked again
(`_environment`, as before every provider call), then `_attempt` starts the
new call with `continuing`: a new `CX-` ID, `ContinuationMode.CHECKPOINT_RESUME`,
the next ordinal of the step and its own `develop/attempt-NNN/` folder, the
same frozen agent settings and command builder, the smaller limits passed
as `max_turns`/`timeout_seconds` only. The `continuation_started` event and
the new call as `STARTING` are saved in one write, before its folder exists,
with the previous call's end (unless the environment check saved that end
just before). Its prompt is `_developer_prompt` built
again (the modified files as they are now) with the brief's text appended
after every instruction (`Brief.section` for this task, iteration and
role); the brief tells the developer to read the files first, not to assume
that what the previous call began finished, and not to repeat an action
outside the worktree whose outcome is unknown. When the continuation also
ends with the turn limit, `_next_call` decides again (`LIMIT_REACHED` until
Step 12; since then the budgets and the calls' activity decide).
`iteration` and `max_iterations` are not touched; the tests, the review and
the gate follow the developer's final answer exactly once, as before.

**When none follows.** For an opted-in task, `continuation_declined` records
the trigger, the reason, the continuations made and, for `BUDGET`, the
refusal, and the call's failure is raised again with its kind (`max_turns`)
and provider, its message ending with the reason in fixed words: the pause
and the recovery decisions are those of before. A Resume is an ordinary
call (`ContinuationMode.NONE`, the step's full limits), admitted by the
budgets as in Step 05.

**Crash safety.** A crash before the combined write leaves the previous call
saved as `RUNNING` (or, when the environment check saved it, ended):
the next run pauses with `attempt_uncertain`, or makes an ordinary call
that the budgets admit or refuse; the continuation is never started from a
half-saved decision. A crash after it leaves the continuation `STARTING`
without a folder (closed as `NOT_STARTED`) or `RUNNING` (`attempt_uncertain`).
No provider call is started twice.

**Events.** `continuation_started` (`attempt`, `after`, `mode`,
`continuation` and `of`, the applied `turn_limit` and `timeout_seconds`, the
step's frozen `step_turn_limit` and `step_timeout_seconds`, and `remaining`:
scope, unit, limit, used, unknown and remaining of every limited budget line
before the call was charged); `continuation_declined` (`after`, `reason`,
`made`, and `budget`, `process_tree` or `brief`); `attempt_started` and
`attempt_ended` gain `continuation` (and `after`) for a continuation only.
No event of a task that did not opt in changes (`DECIDED` holds).

**Not in this step.** The reviewer was not continued (see Step 08 below),
no provider session is resumed (Step 10), progress is not measured (Steps
11-12), and a released call blocks automatic continuation of its step
rather than being reconciled (Step 09).

- Tests: `tests/test_auto_continuation.py` (28 tests: the continued step
  end to end with the emulated CLI of `tests/test_attempts.py`, the sizing
  examples, every declined reason, crash and interruption, the bound
  policy, the controller on edited states, and `next_call` on records made
  by hand). Eighteen new mutation protections, named `continuation:`.

# Automatic continuation of the reviewer (Step 08)

November 9, 2026. The same opt-in as Step 07 (a bound policy, schema 2, with
`adaptive` and `continuation.checkpoint_resume` true), the same decision,
sizing, controller and events: no second budget manager and no second
controller. A reviewer call whose final answer could not be used as a review
is followed by **one** new, complete and independent review of the same
files, in the same iteration and `review` phase.

**What is followed.** `execution.FOLLOWED` names, by phase, the one ending a
continuation may follow: for the developer `TURN_LIMIT_REACHED` (failure kind
`max_turns`), for the reviewer `INVALID_FINAL_OUTPUT` with failure kind
`empty_output` (no final answer, or an empty one), `invalid_output` (a final
answer too large) or `invalid_review` (an answer `parse_review` cannot read,
truncated JSON included, or an approval that leaves a criterion of the
reviewer without an outcome, `IncompleteReview`). These come from the CLI's
final result and the backend's reading of it (`execution.outcome_of`), never
from what the agent wrote while it worked. A review that was read ends its
attempt `COMPLETED` and is never followed, whatever its verdict: a valid
`CHANGES_REQUESTED` or `BLOCKED` goes through settlement and the workflow
as before, and criticism is never taken for a failure. A reviewer's turn
limit, quota, a timeout, an interruption, a permission or environment error
and a provider error are not followed (`NOT_AN_UNUSABLE_ANSWER`, opted-out:
nothing is recorded), as for the developer.

**Decision.** `execution.next_call` reads the phase's ending first, then the
Step 07 conditions in their order, and for a review one more:
`WORKSPACE_CHANGED` when the call's `workspace_before` is unknown or differs
from its `workspace_after` (a reviewer is read only, and a second review
must be of the files the first was asked about and the tests ran on).
`NOT_THE_DEVELOPER` is no longer given (kept so a saved event stays
readable). `core._next_call(…, role)` then adds, for both roles, the call
that failed being the one just started, the process-tree rule of decision
D4 (none on native Windows until Step 09 narrowed it), the brief of this task, iteration, role,
previous call and frozen settings, and for a review that the brief's
fingerprint of the files now equals the call's `workspace_after`
(`WORKSPACE_CHANGED`, `changed_after_call` or `unknown`); a different role's
step raises the failure unchanged. `sized_call` sizes the call from what
every budget line has left: calls and seconds for any provider, Claude
turns only for Claude (a Codex step has no turn line and its continuation
no turn limit).

**The call.** `core._continued` (Step 07's `_develop`, now for both roles)
wraps `_attempt`. For the reviewer it passes `accept`, the review's reading
(`parse_review` then `settle_review`), to each call's attempt: an answer it
refuses ends that attempt `INVALID_FINAL_OUTPUT` and nothing of it is kept,
settled, recorded in the ledger or linked to a finding (`settle_review`
raises `IncompleteReview` before it records anything). Only a failure of a
kind its role may be continued after reaches `_next_call`; every other
failure, and the continuation's own failure, go to the run's pause as before.
The environment is checked again (`reviewer_ready`, reviewer only). The
continuation is a new `CX-` attempt in its own `review/attempt-NNN/`
folder, as `CHECKPOINT_RESUME`, with the same frozen agent settings and
`agents.command`: the reviewer's read-only restrictions (Codex `read-only`
sandbox and `--ephemeral`, Claude `--restricted` with `Read,Glob,Grep` only
and no MCP), the same model, no custom arguments, no native session resume;
only `max_turns` (Claude) and `timeout_seconds` may be lower. Its prompt is
`_review_prompt` with the same instructions, the same criteria and evidence
brief, the same test results and the same answer format, followed by the
checkpoint brief (`continuation` parameter, empty otherwise). The answer
that is read is settled exactly once, through findings, the evidence ledger
(its record names the continuation's own reply file), the code approval and
the gate. A continuation whose answer cannot be used either is not followed
again (`LIMIT_REACHED`); the task pauses with that failure's kind, as before.
Nothing before the review runs again: no developer call, no test run, no
request for tests.

**The brief.** `continuation.prepare(role="reviewer")` already accepted an
attempt that ended `INVALID_FINAL_OUTPUT` (only `COMPLETED`, a request for
tests and an uncertain attempt are refused), so its eligibility did not
change. The previous reply is quoted as `[REPORTED]` data with `| ` before
each line, cut with "(cut)" when longer than an excerpt, never `VERIFIED`;
an empty answer leaves no reply file and is said as `[UNKNOWN]`. The
reviewer's "what to do now" gained one line: a new, complete and independent
review, never a repair, reformat or completion of the previous answer, and
never its verdict, issues or outcomes taken over.

**Files that changed.** A reviewer call that changed the files is not
followed: the pause keeps `invalid_review`, the attempt record keeps both
fingerprints, nothing is undone, and the next Resume finds the test results
about other files (`stale_tests`) and runs the tests again before any review.

**Events.** As in Step 07, with `phase: "review"`; `continuation_started`
gains `brief`, the SHA-256 of the brief its prompt carries (both roles);
`continuation_declined` gains `workspace` for `WORKSPACE_CHANGED`. A review
that settles after a continuation is one `review_completed`; the first
attempt's `attempt_ended` says `INVALID_FINAL_OUTPUT` with its failure kind.

**Crash safety.** As in Step 07: the decision event and the continuation's
`STARTING` record in one write, before its folder exists; an attempt
without an end pauses with `attempt_uncertain` until the user releases it;
a released call of the step blocks every automatic continuation of it; the
count of continuations is read from the saved attempts, so a Resume never
resets it.

**Not in this step.** Crash reconciliation and process-tree supervision on
native Windows (Step 09), native session resume (Step 10), progress and
stagnation (Steps 11-12), the Execution Center (Steps 13-14).

- Tests: `tests/test_reviewer_continuation.py` (28 tests with the emulated
  CLI of `tests/test_attempts.py`: Codex and Claude reviewers, every kind of
  unusable answer, valid verdicts never followed, settlement and the gate
  after a continuation, two unusable answers, budgets, quota and timeouts,
  D4, files changed during and after the call, a released call, crashes,
  both steps continued in one task, the controller on edited states, the
  brief bound to its role, and `next_call` on records made by hand). Four
  new mutation protections, named `continuation:`; two Step 07 ones
  follow the generalized code and two more also run the new tests.

---

[Next · Crash reconciliation and process supervision (Step 09)](process-supervision.md)
