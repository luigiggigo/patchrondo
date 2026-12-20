[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 20. Adaptive Execution: records and limits

Phase 2.5, Adaptive Agent Execution, is planned in steps
([audit](../PHASE_2_5_AUDIT.md), section 8). Steps 01 and 02 (November 8,
2026) add `execution.py`: data contracts and the resolution of limits.
Step 04 (the same day) records each agent call of a step whose project
enabled execution; see "Attempt lifecycle (Step 04)" below.

- **Records (Step 01).** `AttemptRecord` (one start of a provider CLI for one
  step, ID `CX-0001`), `StepExecution`, `ExecutionRecord`, `BudgetState`
  and `BudgetLine` with an explicit `Unit` (`claude_turns`,
  `provider_calls`, `seconds`, `tokens`). Loading is strict: an unknown or
  newer schema, a field of another type (`True` is not a number) or a record
  that contradicts itself raises `InvalidRecord`, and the saved value is
  left as it is. A state without the `execution` key has no record. An
  attempt's outcome describes the call only; nothing here can mark a phase
  or a task done.
- **Settings (Step 02).** `settings_of(cfg)` validates the optional
  `execution` section of `config.json` into `ExecutionSettings`: a profile
  (`ExecutionProfile`: `fast`, `standard`, `deep_autonomous`, `custom`),
  `ExecutionLimits` of three scales (a call and a step per role, the task),
  continuation and no-progress settings. `core.validate_config` calls it,
  which makes every reader of the configuration refuse a section this
  version cannot use; the section is never rewritten or defaulted into the
  file. Named profiles can only be narrowed; `custom` must give every
  limit; contradictory limits are refused rather than adjusted.
- **Limits (Step 02).** `resolve(cfg, provider, role, agent_values, …)`
  returns `EffectiveLimits`: the call's Claude turns and timeout with their
  `Source`, and the step and task budgets as `Unit` maps that
  `BudgetState.open` and `ExecutionRecord.begin_step` take. Off, it is the
  adapter's formula (`max_turns or workflow.claude_max_turns`,
  `timeout_seconds or workflow.agent_timeout_seconds`) and no budget. On,
  the profile's value is capped by an agent setting that is set and by a
  configured workflow value; replaced and capped values are listed in
  `notes`. Codex calls have no Claude turns (`NOT_APPLICABLE`) and no turn
  line in their step budget.

Boundaries:

- Only `core.py` imports the module: `validate_config` for `settings_of`,
  and the wrapper around a call with the user's release (Step 04;
  `tests/test_execution.py` checks the list). Since Step 06
  `continuation.py` reads the records too, never changing one; since Step 07
  `core._next_call` and `core._develop` read the continuation decision.
  `agents.command`, the
  adapters, `recovery` and the gate do not read the section or the
  resolution. Without the section, or with it off, commands, timeouts,
  events, checkpoints and pauses are what they were
  (`tests/test_execution_config.py`, `EngineCompatibilityTests`;
  `tests/test_attempts.py`, `LegacyTests`).
- Profiles are not agent presets (model and effort) and not gate policies
  (`gate.POLICY` stays `standard`). The section has no field for a model,
  a tool, a permission or a sandbox. `native_resume` accepted only `"off"`
  until Step 10 added `"probe_then_use"` (below).
- No task override and no global level: the project's configuration alone.
  `workflow.claude_max_turns` stays outside `core.TASK_OVERRIDES`; a task's
  turn limit stays the agent setting `max_turns` at task level.
- Step 04 freezes the resolution of a call's limits with the step (audit
  decision D2), so that a resume or a retry does not run with a policy
  edited meanwhile.

## Attempt folders (Step 03)

`runfiles.py` describes where a task's runs write and what readers accept:

    runs/iteration-NNN/<file>                       flat: every call and check of an iteration
    runs/iteration-NNN/test-draft-KK/<file>         one request for tests (`core._draft_folder`)
    runs/iteration-NNN/<phase>/attempt-NNN/<file>   one attempt of a step; phase `develop` or `review`

- **Allocation.** `allocate(task, iteration, phase, ordinal=None)` creates
  the folder of a new attempt exclusively (`mkdir` without `exist_ok`): a
  folder that exists, also one left by a crash, is never reused, and
  without an `ordinal` the number is past every attempt folder of the step.
  Iterations and ordinals are 1-999 (`execution.ITERATION_LIMIT`,
  `ORDINAL_LIMIT`), phases the values of `execution.Phase`; anything else,
  `True` included, is refused before a folder is made. `runs`, the
  iteration and the phase folder must be folders themselves, never a link,
  a junction or a file (`UnsafeFolder`). The adapter writes each attempt's
  `<role>.prompt.md`, `.stdout.log`, `.stderr.log`, `.reply.md` and
  `.active-process.json` there through `atomic_text` and `process.execute`,
  unchanged.
- **Readers.** The forced unlock (`TaskLock(force=True)`) reads every
  `*.active-process.json` at the depths writers use, whatever the folders
  are called (`process_files`): a malformed attempt name still counts, an
  unreadable or non-object file keeps the lock, and on native Windows any
  PID keeps it (`storage._alive`). The Logs tab (`app._logs`) lists each
  attempt folder as its own group after the flat files and the requests
  for tests of its iteration, by IDs `iteration-NNN/<phase>/attempt-NNN/<file>`
  matching `runfiles.LOG_NAME`, never through a link, a junction or another
  reparse point (`runfiles.attempts`, `plain_file`). The evidence bundle
  accepts the same names (`bundle.LOG_NAME` is `runfiles.LOG_NAME`) and
  checks every folder from `runs` to the file. A review record names its
  reply with `runfiles.log_name`, which for the flat folder is the name it
  always gave (`iteration-NNN/reviewer.reply.md`). The verification runner
  and the test stage keep their flat files.
- **Writers.** Since Step 04, `core._attempt` allocates the folder of each
  attempt of a recorded step, with the record's ordinal; a step without a
  record still gets the flat iteration folder. Tasks are never migrated: a
  task written flat stays flat, and a task that holds flat files, requests
  for tests and attempt folders is read whole.
- Tests: `tests/test_runfiles.py`.

## Attempt lifecycle (Step 04)

A step is recorded when it first starts while its project has
`execution.enabled` (`core._step_settings`, called before the event that
starts the step, so its frozen agent settings, its record and its frozen
limits are saved in one write). A step already recorded keeps its record and
its limits whatever the configuration says later; a step whose agent settings
were frozen without a record (started before, or by an earlier version) runs
as it started, flat; a task without the `execution` key gains none until such
a step. The record is `state["execution"]` (`ExecutionRecord`): the next
attempt number, the task's budget and the current step (`StepExecution`, with
its `CallLimits` and `profile`). Earlier steps leave the record; the task's
budget keeps their charges and the history keeps their events.

Each call of a recorded step goes through `core._attempt`, in this order:

1. `new_attempt` gives the next ID and the step's frozen `turn_limit` and
   `timeout_seconds`; the state is saved with `attempt_started`
   (`STARTING`). Nothing exists on disk for the attempt yet.
2. `runfiles.allocate` makes its folder with the record's ordinal,
   exclusively. A folder that exists is never written into: the attempt
   ends `ENVIRONMENT_BLOCKED` / `NOT_STARTED` and the run pauses with
   `attempt_folder_exists`; the next run takes the next ordinal. A link, a
   junction or a file in the way pauses with `system_error`.
3. `_invoke` calls the adapter with the step's limits given as agent
   settings (`timeout_seconds`, and `max_turns` for Claude), so that
   `agents.command` builds the command as for every call, and with a
   `providers.Observation` for a `metered` adapter. `process.execute`
   fills its `Launch`: the PID and what holds the process as soon as it
   exists; `on_start` after the process file is written, which saves
   `RUNNING`; `stopped` and `kill_refused` when it had to stop it. A start
   the caller cannot record (its save raises) stops the process.
4. The end is put in the state with `attempt_ended`: the outcome from the
   failure kind (`OUTCOME_OF_KIND`; the kinds and pause texts are
   unchanged), the termination (`EXITED`; `STOPPED` only when a process
   group or a job object took the last signal; `UNVERIFIED` otherwise;
   `NOT_STARTED` when no process started, which costs no provider call), the
   seconds measured, the fingerprint after, and the usage the CLI reported
   (`Usage.reported`: Claude's turns, Codex's tokens of
   `turn.completed`; unknown otherwise, charged as the most allowed). Since
   December 20, 2026 Claude's tokens are read too, from its final result, and
   the event names the model, the tokens by kind and the CLI's cost estimate
   ([history](history.md#runs-and-what-their-calls-used)). Tokens are never a
   limit. Since the same day Claude's turns are the distinct `message.id` of its
   `assistant` lines (`ClaudeStream.turns`), one per response of the API, as
   `--max-turns` counts them; `num_turns` counted transcript entries. A
   result `error_max_turns` is charged at least the limit. `num_turns` is
   used when the responses were not counted: no stream, a line that could
   not be read, a response without an ID. No final result stays unknown. An
   answer is saved at once; a failure is saved by the pause, in the same
   write as the pause and any quota retry plan.

A later run uses [reconciliation](process-supervision.md) before further work. A call shown never started and a terminated call without a recorded outcome have distinct effects. If termination remains uncertain the run pauses with `attempt_uncertain`. Use the [read-only diagnosis](../reference/pause-reasons.md#inspect-an-uncertain-call) before considering release. A release supplies no evidence about the call's effects.

These historical Step 04 limits precede [budget enforcement](budgets.md), [automatic continuation](continuation.md) and [crash reconciliation](process-supervision.md).

- No call is started by the record: a run makes the calls it made before,
  and a `max_turns` failure pauses after one call. The step and task budgets
  are charged and never reset; in Step 04 they refused nothing (Step 05
  enforces them, below). Deciding a further call from them is automatic
  continuation, a later step.
- Quota stays with `recovery`: a usage limit ends the attempt
  `QUOTA_EXHAUSTED` / `EXITED`, and a retry is a new attempt of the same step.
- The reviewer's command is built as always (read-only); a reply still goes
  through `parse_review`, the tests and `_complete`. In Step 04 an unreadable
  review was an attempt `COMPLETED` and a pause `invalid_review`; since
  Step 05 it is `INVALID_FINAL_OUTPUT` (records saved before are kept).
- Neither the record nor the history holds a PID or a provider session; the
  process file stays in the attempt's folder, which the lock reads.
- A request for tests (`draft_tests`) is not an attempt: it keeps its
  `test-draft-KK/` folder, and is refused while an attempt is uncertain.
- Tests: `tests/test_attempts.py` (a fake CLI in the process, crashes at
  each boundary, real processes for `Launch`), `tests/test_execution.py`
  (`AttemptLifecycleTests`).

---

[Next · Outcomes, budgets and releases (Step 05)](budgets.md)
