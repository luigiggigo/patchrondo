[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Automatic quota recovery (opt-in)

By default a usage limit pauses the task until you resume it. With automatic
recovery, the `run` or `resume` process stays in the foreground, waits until
the limit should have reset and retries the phase that failed. It never works
around a limit: it only waits, and each retry is an ordinary CLI call that uses
your plan quota exactly like a manual resume.

```bash
patchrondo run T-a1b2c3d4e5f6 --auto-resume
patchrondo resume T-a1b2c3d4e5f6 --auto-resume
patchrondo resume T-a1b2c3d4e5f6 --no-auto-resume   # one run now; a saved retry plan is cancelled
```

Recovery is active when `--auto-resume` is given or `recovery.enabled` is `true`
in the project's `config.json`. `--no-auto-resume` turns it off for one
command. In the interface the same settings are in *Settings → Recovery*, the
Run dialog has a switch for that run, and a task can be created with its own
default.

```json
{
  "recovery": {
    "enabled": false,
    "quota_only": true,
    "max_consecutive_retries": 3,
    "initial_backoff_seconds": 120,
    "max_backoff_seconds": 1800,
    "max_total_wait_seconds": 86400,
    "reset_safety_margin_seconds": 30
  }
}
```

| Setting | Allowed values | Meaning |
|---|---|---|
| `enabled` | `true` / `false` | Default for commands without `--auto-resume` or `--no-auto-resume`. |
| `quota_only` | `true` | Fixed in this version: no other failure is ever retried automatically. |
| `max_consecutive_retries` | 1–10 | Retries allowed without progress before recovery stops. |
| `initial_backoff_seconds` | 10–3600 | Wait before the first retry when no reset time is usable; doubles each time. |
| `max_backoff_seconds` | `initial_backoff_seconds`–86400 | Upper bound for one backoff wait. |
| `max_total_wait_seconds` | 60–604800 | Longest time from the first failure of a streak to a planned retry. |
| `reset_safety_margin_seconds` | 0–3600 | Added to a reset time stated by the provider. |

Values must be JSON booleans and integers; `true` is not accepted as a number,
and unknown keys are rejected. A configuration without a `recovery` section, or
with only some of its keys, uses the defaults above for the rest.

## Three ways to continue a paused task

| | Command | Behavior |
|---|---|---|
| **Manual resume** | `resume` with recovery off, or `--no-auto-resume` | Runs once, immediately. A saved retry plan is cancelled and recorded as such. |
| **Automatic resume** | `run` / `resume` with recovery active, left running | After a usage limit the process saves a retry plan, waits and retries, within the limits above. |
| **Scheduled resume** | a plan saved by an automatic run that has since ended | Nothing runs by itself. Start `resume` with recovery active to wait for the saved time; it does not call a provider earlier. |

There is no daemon, system service or background process. If the waiting
process ends (Ctrl+C, closed terminal, reboot), the plan stays in `state.json`
and the task stays paused until you start a command again. Ctrl+C while waiting
keeps the plan.

## How the retry time is chosen

- Only a pause whose `last_error.kind` is `quota` is retried. `authentication`,
  `configuration`, `stale_tests`, `tests_disabled`, `interrupted`, `timeout`,
  `invalid_review`, `agent_error`, `system_error` and any unknown failure
  always wait for you.
- A reset time is used only when the CLI output states it unambiguously next to
  wording such as "resets" or "retry": a date and time with an explicit UTC
  offset (`resets at 2026-10-10T18:00:00Z`, `resets on Oct 10, 2026 at 6:00 PM
  UTC`), or a relative wait with units (`Retry after 120 seconds`, `try again in
  2 hours 30 minutes`). The retry is planned for that instant plus the safety
  margin, and never before it.
- One provider-specific form is also read. Codex CLI states its reset as local
  wall-clock time without a zone: `try again at 3:45 PM.` on the same day,
  otherwise `try again at Oct 12th, 2026 3:45 PM.`. For a Codex failure this is
  interpreted in the local time zone of the machine, which is the zone the
  Codex process itself used, and rounded up one minute because seconds are not
  printed. The same text from any other source is not used.
- A time without a date or offset (`resets at 9pm`), a time zone name or
  abbreviation, an impossible date or a reset that has already passed is not
  used. The wait is then an exponential backoff: 120 s, 240 s, 480 s … up to
  `max_backoff_seconds`.
- A stated reset can lengthen the wait but never shorten it below the backoff
  for that attempt.
- The count of consecutive failures returns to zero when the task reaches a new
  phase or iteration. After `max_consecutive_retries` retries without progress,
  recovery stops and the task stays paused.
- If the next wait would end later than `max_total_wait_seconds` after the first
  failure of the streak, recovery stops. A known reset beyond that budget is
  not brought forward: no call is made.

`patchrondo status` shows the plan in the `recovery` section of `state.json`
(`resume_at`, `consecutive_failures`, `schedule_source`, `provider`, and
`stop_reason` when recovery has ended). The report shows the same information.
All times are UTC.

## What the interface shows

The task page shows the failure kind, the provider, the reset time when one was
stated, the next attempt, retries used and allowed, where the plan came from
(provider reset or backoff) and why recovery stopped. It keeps five situations
apart, from the real state of the processes and not from the saved status:

| Shown as | Meaning |
|---|---|
| **Running** | A run holds the task lock and its process is verified. |
| **Waiting to retry** | A verified `run`/`resume` process with automatic resume is alive and waiting for the saved time. |
| **Retry planned · nothing waiting** | The plan is saved but no process is waiting. Nothing will retry until you resume. |
| **Recovery ended** | Automatic recovery stopped, with the reason. |
| **Paused** / **Blocked** | A person has to act: a failure that is never retried automatically, or recovery was off. |

A planned retry is not a promise: it happens only while the process that is
waiting for it stays alive. *Resume* lets you choose for that run whether to
use automatic recovery (the run then waits for the saved time before calling
the provider) or to run once now, which cancels the plan. A second automatic
run is refused while one is already waiting, and also while a waiting process
was recorded that the computer cannot verify (*Retry planned · unverified*):
it is not shown as waiting, and it is not assumed to be gone. Running once
now without automatic recovery stays possible in both cases.

## Limits of this version

- **Classification is textual.** A failure is treated as a usage limit when the
  CLI output matches patterns such as "rate limit" or "quota". Standard error
  is read first; standard output decides only when standard error names no
  specific cause, and a reset time stated on either is used. Wording of a login
  failure takes precedence over wording of a usage limit in the same text,
  because waiting cannot fix a login. When a streaming CLI reports an error,
  only that diagnostic and standard error are classified; activity messages
  and event names cannot override them. An unrelated diagnostic that mentions a limit
  is retried too. The retry limit bounds the cost: with the defaults, at most
  three extra calls.
- **Real limit messages have not been observed.** No test has hit a real usage
  limit. The Codex form above was taken from the public source of codex-cli
  0.160.1, not from a live failure, and may change between versions. For
  Claude Code no reset format could be established, so its usage limits are
  expected to fall back to the backoff. With the defaults that is three
  retries within about 14 minutes, after which recovery stops; a limit lasting
  several hours then still needs a manual resume or larger backoff settings.
- **The waiting process must stay alive.** Automatic resume happens only while
  it runs. The interface recognizes a waiting process started by 0.2 from the
  marker it writes; a process it cannot verify is shown as *unverified*.
  While that lasts, the project cannot be removed from the list and a second
  automatic run of the task is refused. The marker goes away by itself when
  the process is verified gone; if it never can be, the task page shows the
  file to delete after you have checked that the process is not a PatchRondo
  run.
- **Locks are never recovered automatically.** If the task lock exists when a
  retry is due, recovery stops with an error and leaves the lock and the plan
  untouched. `--unlock` applies only to the run you start by hand, never to an
  automatic retry. Native Windows needs the process identity and confirmation that recorded processes have ended. See [Windows diagnostics](../troubleshooting/windows.md).
- **Starting it twice is safe but pointless.** Two waiting processes for one
  task never call a provider at the same time or twice for one plan: the task
  lock and a check of the saved plan under that lock decide. The process that
  meets the lock stops.
- Setting `recovery.enabled` to `false` stops a process that was activated by
  the configuration at its next wake-up, without a provider call.
- **Budgets bound retries too.** With Adaptive Execution enabled, a retry is
  one more call of the same step and must fit its budgets like any call.
  When it would not, no retry is planned, or a saved plan is stopped instead
  of started: recovery ends with "a budget of the step or the task could not
  take another call", the pause still says `quota`, and the next manual run
  pauses with `budget_exhausted` without calling anything. With the
  `standard` profile that means one retry per step. A streak of usage
  limits ends only when the task moves past the step it happened in; a retry
  that answered shows the provider is available again, and is not counted
  as progress of the task.

---

[Next · State layout](state.md)
