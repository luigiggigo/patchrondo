[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Adaptive Execution: limits and recorded calls

Phase 2.5 (Adaptive Agent Execution) adds an optional `execution` section to
a project's `config.json`. Without it, or with `"enabled": false`, a run
starts the same commands with the same `--max-turns` and timeout, writes the
same flat files, saves the same state and pauses where it always did.

With `"enabled": true`, every agent call of a step that starts afterwards is
recorded (since November 8, 2026):

- **One record per call.** Each call is an attempt with its own ID
  (`CX-0001`, never given twice in a task), saved in `state.json` under
  `execution` *before* anything is started, then marked running once its
  process exists, then ended with how it ended (`COMPLETED`,
  `TURN_LIMIT_REACHED`, `QUOTA_EXHAUSTED`, `TIMEOUT`, …), whether its
  process and what it started are known to have stopped, how long it took
  and the usage its CLI reported. The history gets `attempt_started` and
  `attempt_ended`. A call that answered is not a finished step: the review
  is still parsed, the tests still run, and only the completion gate
  finishes a task.
- **One folder per call.** `runs/iteration-NNN/develop/attempt-NNN/` and
  `runs/iteration-NNN/review/attempt-NNN/` hold that call's prompt, command,
  transcript, error output and answer; nothing of an earlier call is
  overwritten. The Logs tab lists each one; a review record names the
  answer of the call that gave it.
- **Limits frozen with the step.** The Claude turn limit and the timeout of
  a call come from the profile (see the precedence below) and are frozen
  when the step first starts: a Resume, a retry after a usage limit and an
  edited configuration do not change them for that step. The next step
  starts with the configuration of then.
- **Usage, observed and charged.** Claude's turns are the model's responses in
  its activity (one response that starts several tools is one turn), or, with
  live activity off, the number in its final result, which can be higher.
  Codex's tokens come from its completed turns, Claude's from its final
  result. A value the CLI did not
  report stays unknown and is charged as the most the call was allowed. The
  step and task budgets of the profile are charged, once per call, and are
  never reset by a failure or a Resume. **Unless the task opted in to
  automatic continuation (below), nothing continues a step by itself**: a
  turn limit pauses after one call; a Resume is one more call.
- **Automatic continuation of the developer (opt-in, since November 9,
  2026).** With `"adaptive": true` and `continuation.checkpoint_resume`
  left `true`, as bound to the task, a developer call that ends with
  Claude's own turn limit (`error_max_turns` in the CLI's final result) is
  followed at once by a new call of the same step (as many as the step's
  budget admits while the calls keep changing the files: two calls in all
  for a standard step, three for a deep one): same iteration,
  same `develop` phase, same provider, model, tools, sandbox and frozen
  settings, a new attempt ID and folder, and a prompt that ends with a
  checkpoint brief of the work so far (what is verified, observed,
  reported by an agent, or unknown; the criteria still open; the previous
  call's outcome; the files as they are now). The provider's own session is
  not resumed. The new call never has more than the step's frozen limits,
  and less when the budgets have less left: after a call that used 41 of a
  step's 80 turns, the next is started with `--max-turns 39`; its timeout is
  lowered the same way to the seconds the step and the task have left. What
  was charged stays as it was. No continuation follows, and the task pauses
  with `max_turns` as before, its message saying why, when: the step already
  made two calls in a row that each reached the turn limit and left the
  files unchanged, or, after a continuation, a call whose effect on the
  files could not be measured (since November 11, 2026: before, one
  continuation per step was the bound); the budgets have no call, no turn
  or fewer than 60 seconds left; a call of the step was released (what it did is unknown); the call
  did not end by itself; nothing showed that every process it started was
  held by a process group (POSIX, WSL2) or a job object and had ended,
  everything it started included, when the call returned; the CLI left
  processes running when it exited (they are stopped); **on native Windows,
  a real CLI** (agent calls there are supervised by a job object since
  November 10, 2026, but real Claude Code and Codex have not been validated
  inside one, so their calls are not continued); a process file is left in
  the task's runs; or no brief can be prepared. A
  quota limit, a timeout, an interruption, an error and an unusable answer
  of the developer are never continued; quota retries stay with automatic
  recovery. The environment is checked again before the new call. The tests
  and the review run once, after the developer's final answer. The history
  gets `continuation_started` (which call, after
  which, with which limits, and what each budget had left) or
  `continuation_declined` (why not), and `attempt_started`/`attempt_ended`
  name the continuation. A Resume after such a pause is an ordinary call
  with the step's full limits, admitted by the budgets as before, except
  when the continuation was decided and never started (a run lost in
  between, a folder in the way): the Resume then carries out that
  continuation, at the size the budgets admit, once.
- **Automatic continuation of the reviewer (same opt-in, since November 9,
  2026).** A reviewer call whose final answer cannot be used as a review
  (empty, too large, not the JSON the review needs, truncated, or an
  approval that gives a criterion of the reviewer no outcome) is followed
  at once by **one** new, complete and independent review of the same
  files: same iteration and `review` phase, same provider, model and frozen
  read-only settings (Codex `read-only` sandbox, Claude `Read,Glob,Grep`
  only), a new attempt ID and folder, and the same review prompt followed by
  a checkpoint brief in which the previous answer is quoted as reported
  data and the reviewer is told to review again rather than repair it.
  Codex is held to its calls and seconds, Claude also to its turns; a
  smaller call is started when the budgets have less left. The second
  answer is read like any review: only an answer that is read decides
  anything, and an unusable answer is never taken for an approval. A review
  that was read, `APPROVED`, `CHANGES_REQUESTED` or `BLOCKED`, is never
  followed, and neither is a reviewer's turn limit, quota, a timeout, an
  interruption or an error. No continuation follows, and the task pauses
  with the answer's failure (`invalid_review`, `empty_output` or
  `invalid_output`) as before, its message saying why, when: the step
  already made its one new review; the budgets have too little
  left; a call of the step was released; the reviewer call changed the
  files, or they changed after it (a Resume then runs the tests again first);
  on native Windows, where no automatic continuation starts; a process file
  is left; or no brief can be prepared. The developer is not called again
  and the tests are not run again for it.
- **Budgets are hard limits** (since November 8, 2026). A call starts only
  if the budget of its step and the task's budget can both take the most it
  may use: one provider call, its timeout and, for Claude, its turn limit.
  Otherwise the task pauses with `budget_exhausted` before anything starts,
  and the message names the limit and its unit, for example "2 of 2
  provider calls used" or "41 of 80 Claude turns used, and the next call may
  use 40". Budgets are frozen when the
  step and the task first start: a Resume, a retry after a usage limit, an
  edited configuration or turning execution off do not raise them.
- **A task keeps the policy it started with.** The `execution` section a
  task's first recorded call ran under is kept in that task's record. Every
  later step of the task is recorded and limited by it, and its task budget
  keeps counting, even if you turn the section off, remove it or choose
  another profile: those changes apply to tasks recorded afterwards. A task
  that never had a recorded call keeps running without a record. If a
  task's state has lost its record while its `runs` folder still holds
  recorded calls, the task pauses with `execution_record_missing` instead of
  running without one: put back its `state.json`. A task recorded before
  November 9, 2026 does not hold a policy of its own: it follows the
  project's section while that is on, and pauses with
  `execution_policy_missing` while it is off.
- **Requests for tests count.** In a recorded task, asking the developer to
  write tests is a recorded call of the developer's step, in its own
  `test-draft-KK` folder: it must fit that step's budget and the task's, it
  is charged once, and a lost one holds the task like any call. With the
  `standard` profile a developer step allows the development and one
  request. The calls recorded so far and the evidence are
  kept, and a Resume changes nothing while the budget still refuses the
  call. This version has no way to amend a budget: create a follow-up task
  to go on. With the `standard` profile a step allows two calls, so a turn
  limit can be resumed once in the same step, and only when the turns left
  in the step still cover a whole call (a call that used 41 of its 40 turns
  leaves 39 of 80, less than the next call's 40).
- **How a call ended.** Each call gets one outcome: `COMPLETED` (an answer in
  the form its role needs), `TURN_LIMIT_REACHED`, `QUOTA_EXHAUSTED`,
  `TIMEOUT`, `INTERRUPTED`, `PERMISSION_DENIED` (the system refused to start
  the CLI or to write one of its files), `INVALID_FINAL_OUTPUT` (no answer,
  or an answer the workflow cannot read, such as an unreadable review),
  `PROVIDER_ERROR`, `ENVIRONMENT_BLOCKED` or `UNKNOWN`. A call that answered
  has not finished its step: the review is judged, the tests run, and only
  the completion gate finishes a task.
- **A call that may still be running holds the task.** When a run finds a
  call with no end on record (the run was killed or the computer stopped),
  or a call was stopped while what it started may still run (a stop the
  system did not confirm), it reads what is on record of that call (since
  November 10, 2026): the call's `launch.json`, its process files and the
  identity of the processes they name. A call shown never started is closed
  and the run goes on, charged nothing. A call shown ended with everything
  it started (its record confirmed it, or its process group has no member
  left, or, on native Windows, the job object that held it was closed by
  the end of the run that held it) is recorded as ended, its outcome
  unknown, and the task pauses once with `attempt_reconciled`: check the
  files and resume to start a new call. Otherwise the task pauses with
  `attempt_uncertain`, its message saying what was shown and what is not
  known, and starts nothing at every Resume until the processes are shown
  gone or you check that no process of it is left and release it.
  `patchrondo release-attempt T-a1b2c3d4e5f6 CX-0003` without
  `--confirm-stopped` only shows what is on record; with it, it releases the
  call:

  ```bash
  patchrondo release-attempt T-a1b2c3d4e5f6 CX-0003 --confirm-stopped
  patchrondo resume T-a1b2c3d4e5f6
  ```

  The release only records your statement; it runs nothing, and
  `--confirm-stopped` is required because PatchRondo cannot verify it (a
  missing process file proves nothing). It is refused unless the task is
  paused (a task left running by a killed run: resume it first, which pauses
  it and names the call), for any call but the one the pause names, while
  the call's folder cannot be read, while it holds a process file of a
  process that may be alive, as `--unlock` is (on native Windows, any
  process file that does not name its process's identity: remove it
  yourself once you checked), and while its launch record names a process
  shown running. Releasing says nothing
  about what the call did: its outcome stays unknown, it stays charged the
  most it was allowed, its files are not used as an answer and nothing is
  undone. A call saved as starting whose folder was never made provably
  started nothing, and is closed by the next run.
- A step that started before execution was enabled finishes as it started,
  flat and without a record. A record this version cannot read pauses the
  task with `execution_unreadable` and is kept as it is.

```json
{
  "execution": {
    "enabled": true,
    "profile": "standard",
    "adaptive": false,
    "limits": {
      "call":  {"developer": {"claude_turns": 30}},
      "task":  {"provider_calls": 40}
    },
    "continuation": {"checkpoint_resume": true, "native_resume": "off"},
    "no_progress_windows": 2
  }
}
```

- `enabled` (required, boolean). `profile` is required when it is `true`:
  enabling chooses a profile's limits explicitly. `adaptive`,
  `continuation` and `no_progress_windows` (1-10) are optional, with the
  defaults above. `adaptive: true` with `checkpoint_resume: true` turns on
  the automatic continuations of the developer and of the reviewer
  described above. Since November 11, 2026 `adaptive: true` also pauses a
  task between two iterations when `no_progress_windows` iterations in a
  row were verified without any verified progress (`no_progress`), or when
  something that passed fails on the files now (`regression`): see
  "Iterations without verified progress" below.
- **Iterations without verified progress** (`adaptive: true`, since
  November 11, 2026). Each iteration's checks and review are compared with
  what was on record when its developer started. Verified progress (a
  check that passes for the first time or passes again after failing, a
  criterion newly verified, a finding resolved by a record) starts the
  count again; changed files, an answer, an approval or a passing check
  that passed before are not progress. An iteration that was verified and
  showed none adds one to the count; one that could not be judged (no
  check or review on these files, a file that could not be fingerprinted,
  a record that could not be read, records that disagree, an agent call
  whose effects are unknown) adds nothing and resets nothing. When the
  count reaches `no_progress_windows` the task pauses with `no_progress`
  before the next iteration, naming the iterations and the findings
  reported in each; when something that passed fails on the files now it
  pauses with `regression`, naming the records. Neither is a verdict on
  the code: Resume starts the next iteration and keeps the count. The
  history has a `progress_window` event for each iteration.
- **The count is never started again from zero** (since November 22,
  2026). The task's `adaptive` record holds it. If that record is removed,
  put back as an older copy, or no longer matches what was saved beside it
  (each iteration's `progress_window` event, the start its
  `development_started` names, the task's iteration and execution policy),
  the task pauses before any agent call with `adaptive_state_missing` or
  `adaptive_inconsistent` (`adaptive_unreadable` when it cannot be read at
  all), naming the problem's code under `last_error.integrity`. Nothing is
  replaced, counted or charged, and a Resume does nothing until the record
  matches again: put back the task's `state.json` as PatchRondo saved it,
  or create a follow-up task. Turning the project's section off does not
  lift it. PatchRondo cannot tell when the whole `state.json` was put back
  as an older copy of itself.
- `native_resume` is `"off"` (the default) or, since November 10, 2026,
  `"probe_then_use"`, which needs `checkpoint_resume: true`. With it, an
  automatic continuation goes on in the session of the call it follows
  when the installed CLI's own help shows that this can be done with the
  step's settings, and is a checkpoint resume otherwise; the task's record
  says which and why. This version never resumes a real CLI's session: the
  setting has an effect only with simulated providers until the validation
  with real providers at the end of Phase 2.5, and no Codex session is
  resumed (`--ephemeral`, and no `--sandbox` in the resume form of the
  observed versions). See [ARCHITECTURE](../ARCHITECTURE.md#native-session-resume-step-10).
- **Settings → Execution** (per project, since November 22, 2026) edits this
  section: on or off, the profile (Fast, Standard, Deep autonomous, Custom)
  with its limits, every limit of the custom profile, `adaptive`,
  `checkpoint_resume` and `no_progress_windows`. The section is saved whole
  and only once PatchRondo's own validation accepts it; what it refuses is
  shown with its reason and nothing is written. `native_resume` has no
  control while no provider is validated for it, and is kept as written.
  A change applies to tasks recorded afterwards: a task keeps the policy and
  budget it was bound to at its first recorded step.
- The section is project-level only: a task cannot override it, and there
  is no global level. It is validated even while `enabled` is `false`, so
  switching it on never makes a configuration unusable. A configuration
  without the section is not changed.
- Unknown fields, a boolean or a decimal where a whole number is expected,
  zero, negative values and values above the hard limits are refused, and
  the whole configuration with them: nothing is repaired or defaulted. A
  task with such a configuration does not start.

Execution profiles set limits only. They are not the agent presets (Fast,
Balanced, Max quality choose a model and an effort) and not a gate policy;
they never change a model, a tool, a permission or a sandbox.

| Limit | `fast` | `standard` | `deep_autonomous` |
|---|---:|---:|---:|
| Claude turns per developer call / per developer step | 25 / 25 | 40 / 80 | 50 / 150 |
| Claude turns per reviewer call / per reviewer step | 12 / 12 | 15 / 30 | 25 / 50 |
| Timeout of one call | 1800 s | 2700 s | 3600 s |
| Calls per developer step / per reviewer step | 2 / 2 | 2 / 2 | 3 / 2 |
| Seconds per developer step / per reviewer step | 3600 / 3600 | 5400 / 5400 | 10800 / 7200 |
| Calls per task | 20 | 60 | 150 |
| Seconds per task | 36000 | 162000 | 540000 |

Turns per call and per step, the timeout and the calls per task are the
specification's starting values, to be calibrated. The calls of a step are
derived (enough calls for its turns, at least two), and the seconds of a step
or a task are its calls times the timeout. `workflow.max_iterations` is not
part of a profile and stays as configured; step and task budgets do not
depend on it.

`limits` has three scales, each in named units: `call` and `phase` per role
(`claude_turns`, `seconds`; `phase` also `provider_calls`), and `task`
(`provider_calls`, `seconds`). Tokens are observed only and cannot be a
limit. With `custom` every limit must be given; with a named profile a
limit may only be lowered. Limits that contradict each other are refused,
never adjusted: a call above its step, a step's calls or seconds above the
task's.

Precedence of the limits of one call:

| | Claude turns of a call | Timeout of a call | Step and task budgets |
|---|---|---|---|
| No section, or `enabled: false` | agent setting `max_turns` if set, otherwise `workflow.claude_max_turns` (as before) | agent setting `timeout_seconds` if set, otherwise `workflow.agent_timeout_seconds` with a task's override (as before) | none |
| `enabled: true` | the smallest of: the profile's value (or `execution.limits`), agent setting `max_turns` if set, `workflow.claude_max_turns` if configured | the smallest of: the profile's value (or `execution.limits`), agent setting `timeout_seconds` if set, `workflow.agent_timeout_seconds` if configured | the profile's, or `execution.limits` |

- An agent setting is "set" at any of its three levels; the nearest level
  decides as always (task, then project, then global), and a step keeps the
  value it was frozen with.
- A workflow value is "configured" when it differs from what `initialize`
  writes (12 turns, 900 seconds), or, for the timeout, when the task
  overrides it. A value equal to PatchRondo's default cannot be told from the
  same value typed again; it is read as the default, which enabling a
  profile replaces.
- A profile never raises a value that is set or configured: it can only cap
  one. Each value replaced or capped is listed in the resolution's `notes`.
- Codex has no Claude turns: its calls are limited by calls and seconds.
  Tokens and the cost Claude Code estimates are only observed, for both
  providers. Usage a CLI did not report stays
  unknown and is charged as the most the call was allowed.

---

[Next · Automatic quota recovery (opt-in)](recovery.md)
