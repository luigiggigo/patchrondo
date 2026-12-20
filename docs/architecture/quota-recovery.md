[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 8. Quota recovery

Recovery adds no task status or phase. A task that meets a usage limit is still
`paused` at the failed phase with `last_error.kind == "quota"`; what changes is
an optional `recovery` section in `state.json` and who calls `run_task` next.

**Responsibilities.** `providers.quota_hint` only parses: it returns a reset
instant when the CLI output states one unambiguously, relative waits being
converted with the instant the failure was observed. Classification rules are
an ordered list in which authentication precedes quota, so text that names both
is never retried automatically. Both output streams of a failed CLI are read:
stderr decides the failure kind, stdout only when stderr is inconclusive (so
agent text cannot turn a login failure into a usage limit), and a reset stated
on either stream is kept. One form is provider-specific: Codex prints its reset
as local wall-clock time without a zone, so for Codex failures only that form
is read in the local zone of the host and rounded up a minute; in an hour
repeated by a clock change the later instant is taken. `AgentFailure` carries
`kind`, `provider`, `retry_at` and `retry_after_seconds`. An adapter may set
either reset form: `recovery.stated_reset` counts a wait from the failure time,
uses the later instant when both are present, and `last_error` always saves
the result as `retry_at`. Besides these structured fields, `last_error.message`
keeps the adapter's diagnostic, which for CLI failures is an unfiltered excerpt
of provider output of about 1,200 characters at most. `recovery.plan` is
a pure function that turns the failure count, the hint and the configured
limits into "retry at T" or "stop, because R". `run_task` applies it while it
holds `TaskLock`. `recovery.supervise` is the loop around `run_task` used by
`run` and `resume`: it sleeps between runs and owns no state of its own.

**Persisted section.**

```json
{
  "recovery": {
    "status": "scheduled",
    "consecutive_failures": 1,
    "max_consecutive_retries": 3,
    "first_failure_at": "2026-10-10T14:00:00+00:00",
    "resume_at": "2026-10-10T17:00:30+00:00",
    "phase": "review",
    "iteration": 2,
    "schedule_source": "provider_reset",
    "provider": "codex",
    "stop_reason": null
  }
}
```

`status` is `scheduled` (a retry is planned), `retrying` (a planned retry is
running under the lock) or `stopped` (automatic recovery ended; `stop_reason`
says why). The section is `null` when no recovery is in progress, and absent in
states written by earlier versions. Timestamps are UTC with an explicit offset;
a value without one is rejected rather than interpreted.

**Transitions, all under the lock and saved with the existing atomic write.**

| When | Effect on `recovery` | Event |
|---|---|---|
| Quota failure, recovery active, limits allow | `scheduled`, saved in the same write as the pause | `recovery_scheduled` |
| Quota failure, limits exhausted or reset beyond the budget | `stopped` with `max_consecutive_retries`, `wait_budget_exceeded` or `reset_beyond_budget` | `recovery_stopped` |
| A supervisor starts waiting | unchanged; the lock is taken only for this journal write | `recovery_wait_started` |
| Run starts, plan due and still a quota pause | `retrying` | `recovery_retry_started` |
| Run starts, plan not due | nothing is written and no provider is called | — |
| Checkpoint with a new phase or iteration, or `done`/`blocked` | `null`; the failure streak ends | `recovery_completed` |
| Same phase fails on quota again | `scheduled` with the count incremented, or `stopped` | as above |
| Any other failure during a retry | `stopped` with that failure kind | `recovery_stopped` |
| Run with recovery inactive (manual resume) | `null` | `recovery_cancelled` if a plan was pending |
| Plan unreadable or the pause is no longer a quota failure | `stopped` with `invalid_schedule`; no call | `recovery_stopped` |

`run_task` evaluates the plan before it clears `last_error`, so a retry cannot
start early because the evidence was already erased. A run that was requested
explicitly while recovery is active honors a pending plan in the same way; for
a quota pause without a plan it first derives one from `last_error`, so a known
reset still holds after a restart or after a pause recorded without recovery.
The retry time is the later of the backoff for that attempt and the stated
reset plus the safety margin, rounded up to a whole second.

**Locks and concurrency.** The supervisor never sleeps inside `TaskLock`. When
it wakes, it calls `run_task` with the `resume_at` it waited for. Under the
lock, `run_task` rereads the state and proceeds only if that exact plan is
still persisted, still a quota pause and due. Two supervisors for one task are
therefore safe: the lock prevents simultaneous provider calls, and the one that
arrives after the other has rescheduled finds a different `resume_at`, makes no
call and waits for the new plan. A supervisor that meets the lock when its retry
is due stops with an error: it cannot tell a live run from a dead runner, and
it never unlocks. `--unlock` is passed only to the first, explicitly requested
run. While waiting, the supervisor reads `state.json` without the lock only to
end a wait whose plan is gone; that read never authorizes a call.

**Bounds.** Consecutive failures at the same phase and iteration are limited by
`max_consecutive_retries`; the time from the first failure of a streak to a
planned retry by `max_total_wait_seconds`. Progress is limited by
`workflow.max_iterations`, so the number of runs one supervisor can start is
finite, and the loop also carries an explicit cycle limit derived from both.

**In the interface.** `run` and `resume` are the only supervisors, as before.
The interface starts them and reads what they persist; it adds no retry logic.
`app.start_run` passes `--auto-resume` or `--no-auto-resume` when the Run
dialog's switch was changed and nothing otherwise, so the configured default
(or the task's override) applies. Whether a process is waiting is answered by
`runinfo` (section 10), which is why a plan is shown as attended only while a
verified process with automatic resume is attached.

**Limits.** There is no daemon: a plan without a waiting process is only data,
and reports and the interface word it that way. A service that keeps plans
attended would be a separate, opt-in process started by the user that runs
`recovery.supervise` for tasks with a due plan, taking the same lock and
obeying the same limits; it is not part of this version, and the interface
must not suggest that one exists. Classification of quota
failures is textual and can be wrong; the retry limit is the protection.
Native Windows requires explicit CLI unlock with [identity and process-tree checks](stop-and-locks.md). Reset formats of the real CLIs have been exercised
with simulated output only.

---

[Next · 9. Home, projects and settings](projects.md)
