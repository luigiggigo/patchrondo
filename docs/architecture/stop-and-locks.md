[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Stopping a run from the dashboard on native Windows (Step 15B.2)

November 25, 2026, the third part of the release hardening. On POSIX the
dashboard's Stop sends SIGINT to the verified run, as Ctrl+C in its
terminal would (`App.stop_run`, unchanged). On native Windows it was
refused: the run is started detached (`CREATE_NEW_PROCESS_GROUP`, its own
console group), so no Ctrl+C reaches it, and the job object of each
supervised agent call (Step 09) is created and owned by the run, another
process than the dashboard. The dashboard holds no handle to it, and
taking one from a PID (or terminating a PID) would trust a number that may
already belong to another program.

**A request the run carries out itself** (`control.py`). A `patchrondo run`
or `--draft-tests` process on native Windows draws a random run ID (`R-`
and 16 hex digits), names it in its attached marker
(`runinfo.attached(run_id=)`, beside its PID and start identity) and in
the events that start its work (`run_started`, `test_draft_started`:
`run`), and starts `control.Watcher`, a thread that looks for
`<task>/control/stop-<run ID>.json` every 0.1 s. The dashboard writes that
file (`control.request_stop`, atomically and once: `os.rename` refuses an
existing file) only when every check holds (`control.availability`):

| Check | Code when it fails |
|---|---|
| Runs advertise a channel and the dashboard uses it: native Windows, `PATCHRONDO_DASHBOARD_STOP` not `0` | `switched_off` |
| A marker whose process is alive with the identity it recorded (`procinfo.state`: a recycled PID is another instance) | `no_active_run` |
| The lock's PID and identity are those of that marker (or, without the lock, the task waits for a planned retry and the marker's run waits with automatic resume) | `runner_unverified`, `run_starting` |
| The marker names a run ID | `no_control_channel` |
| While the run holds the lock, the task has an execution record (its agent calls are supervised) | `not_supervised` |
| Every process file of the task's runs that names its tree names a kill-on-close job object owned by that run; an agent's process file without a tree is a call no job holds; a file that cannot be read | `call_not_held`, `owner_mismatch`, `process_file_unreadable` |
| The page named this run (`run_id` in the request body, from the runtime it showed) | `run_not_named`, `stale_run` |
| No request of this run is pending (a refused one may be asked again) | `stop_requested` (the current status is returned, nothing written) |

The request names the task, the run, the request (`SR-` and 12 hex
digits), and the PID and identity the dashboard verified; the body of the
API names only the run ID. The watcher refuses (`request_mismatch`) a
request whose version, kind, task, run, PID or start identity is not its
own, reads each request ID once, and calls `process.request_stop`.

**In the run** (`process.py`). The run's processes are listed while they
run (`_register` to `_release`, under one lock with `request_stop`, so a
job handle is never used after it is closed). `request_stop` refuses
(`CALL_NOT_HELD`, nothing changed) while a process held by no job object
runs; otherwise it sets the run's stop and asks each job object the run
holds to terminate its processes (`TerminateJobObject`; a refusal is
`TERMINATE_FAILED`: the call goes on until it ends or reaches its time
limit). That answer is not proof. The call's own thread, whose wait ends
when the job is terminated, raises `Stopped` (a `KeyboardInterrupt`, so
every layer handles it as Ctrl+C) and confirms the end as a timeout does:
the job seen with no running process (`_terminate(confirm=True)`, also for
a test command's job), or the stop is unconfirmed (`kill_refused`, the
attempt `UNVERIFIED`, held by Step 09 at the next Resume). A process that
had not started yet never runs: `_spawn` refuses before its launch record,
`_register` stops one created as the stop was accepted, and a supervised
process still suspended is stopped before it is resumed. A call that ended
by itself as the stop arrived is an interruption too; a failure raised
while the run stops becomes the stop. On POSIX (where the dashboard keeps
the signal) a process group is never signalled from here: its call ends by
itself and the next boundary stops the run.

**Boundaries.** From then on the run starts nothing: `core._attempt` raises
before an attempt is admitted, saved or charged (so no automatic
continuation of either role, no native or checkpoint resume and no request
for tests), and every process (agent, test command, probe) is refused by
`_spawn`. The wait for a planned retry ends at once (`process.stop_sleep`,
which the CLI passes to `recovery.supervise`), and the supervisor never
waits again after a run that returned with a stop accepted: the plan stays
saved, as after Ctrl+C. A stop arriving during a checkpoint write lets it
finish (nothing is raised asynchronously); one arriving during completion
lets the gate's completion stand (it starts no process). The pause is the
existing `interrupted`, with `last_error.stop` and the `task_paused`
detail `stop` (`reason` `dashboard_stop`, the run and request IDs); a
request for tests keeps the consent pause and saves the stop in
`test_draft`. The stopped attempt keeps its ID, outcome `INTERRUPTED`,
termination `STOPPED` or `UNVERIFIED`, and its single charge; no answer is
used and no review is read, so nothing is approved and the gate decides
nothing new.

**How it ended** (`stop-<run ID>.answer.json`, written by the watcher
only): `accepted` (with `terminate_failed` when the job refused), or
`refused` with its code; then, when the run ends, `ended` with an outcome:
`stopped` (every stopped process shown ended and the task paused),
`tree_unconfirmed` (one was not, or the record holds the call as
uncertain), `finished` (the run reached its end before the stop could
act), `state_running` or `state_unreadable`. `control.status` reads the
request of the run that holds the task or, when none does, of the run the
latest `run_started` names, and gives the conceptual state:
`STOP_REQUESTED` (written and not read yet, or accepted and ending),
`STOPPED`, `STOP_UNCONFIRMED` (also a run gone without its final answer,
and a `stopped` answer while the record holds the call as uncertain: the
run's word never outweighs the record), `STOP_REFUSED`, `ALREADY_STOPPED`
(the named run had ended, or ended before the stop). A later run without a
channel hides an earlier stop. A run already asked is answered where its
stop stands, never refused, also between its release of the lock and its
own end, while its marker still lives (found by the browser check: a second
request in that window was refused as a run that is starting).

**API and page.** `POST …/stop` takes `{"run_id": …}` (any other key is
refused); it answers `202` with `{"stop": …}` while the stop is on its way
(after waiting up to 3 s for the run's answer), `200` once it stands, and
`409` with `code` `stop_refused` and the `reason` code when it is not
requested; POSIX keeps its answer (`signalled`). `runtime.stop` (`via`,
`available`, `why`, `explanation`, `run_id`, `status`) and `can_stop` come
from the same checks; the execution report's `stop` action carries
`stop_via`, `run_id`, `stop_code` and `stop_status`. None holds a PID, an
identity, a job or a launch record. The header's Stop and the Execution
Center send the run ID the page shows, behind the usual confirmation and
the busy guard; they show *Stopping…* while requested, the backend's
sentence for every other state, the codes only under *Technical details*,
and an unavailable Stop with the backend's reason.
`about.platform.stop_supported` is true on native Windows unless the
channel is switched off.

**Supported and not.** A run started by this version on native Windows,
while it waits for a planned retry (any task), or while it works on a task
with an execution record whose current calls are held by kill-on-close job
objects (and test commands held by a job of their own). Not: a run of an
earlier version or with the switch off, a task without an execution record
while it works (its agent calls are held by no job), a call whose job
could not be made (`child_only`), a lock or marker that cannot be
verified. The run refuses a stop it cannot carry out safely; the dashboard
never falls back to a PID.

**Limits.** The channel is a file in the task's private folder: any process
of the user's account can write it, as it can write `state.json`; it is
not an authentication against the user's own processes. A job handle that
another program duplicated keeps the job open, and nothing then confirms
the end (`STOP_UNCONFIRMED`). Real Claude Code and Codex have not been
stopped this way (no authorized real call). WSL2 and the dashboard on
POSIX are unchanged.

- Tests: `tests/test_dashboard_stop.py` (41; 5 need a job object and run on
  native Windows only): real process trees (the provider, a child, a
  grandchild, an unrelated heartbeat that goes on, a slow start, a natural
  end at the same moment, a stop before any call, repeated requests, a call
  no job holds, a job that refuses termination or cannot report its
  processes, a failure while stopping); the watcher (each field of a
  request, once per request, refusals, outcomes); the dashboard's checks
  (identity and recycled PIDs, the lock, the channel, a task never recorded
  working or waiting, process files, the switch, stale and unnamed runs,
  writing once, status from every answer); the engine with the emulated CLI
  (during development and review, between them, before a continuation,
  during a planned retry's wait and after a quota pause, before a request
  for tests, during a checkpoint write, an unconfirmed end held by Step 09,
  a lost execution or adaptive record still refused); a real `patchrondo
  run` started and stopped by the dashboard in another process. The `stop`
  scenario of `tools/ui_e2e.py`. 21 new mutation protections (`stop:`), one
  earlier one pointed at the new code (637 in all).

# Task-lock recovery and the status of an ending run (Step 15B.3)

November 25, 2026, the fourth part of the release hardening. Invariant: no
recovery or cleanup lets a second run start while the previous run, or a
process it recorded, may still be active.

**Who owns what.** `storage.TaskLock` is the one lock manager: it creates
`.run.lock` (a run of `run_task`, `draft_tests`, the recovery supervisor's
journal write, the dashboard's own short operations) and removes it on
exit; with `force` (`--unlock`, explicit, never automatic) it removes a
lock left behind, under the rule below. `runinfo.attached` writes the run's
marker (`attached/<pid>.json`, PID, start time, run ID) and removes it on
exit; `runinfo.processes` removes the marker of a process shown gone
(display state only, never the lock). `process.py` and `core._mark` write
and remove the process files and launch records of each call;
`core._settle_attempts` and `reconciliation.assess` settle a call after a
crash; `control.Watcher` (the run) carries out a stop request, which only
the dashboard writes. Nothing removes a stop request.

| Moment | Lock | Marker | Process file / launch record |
|---|---|---|---|
| Run starts | absent | written (no `lock` stage) | — |
| Lock taken | created whole (temporary file, then link or rename), names PID, start time, task, run ID | `lock: held` | — |
| Agent call | held | held | written before the CLI runs; `ended` before the file is removed |
| Run pauses or ends | removed | `lock: released` until the process exits | none left |
| Run crashes | left | left (removed by the dashboard once the process is shown gone) | left with the call's identity and its job's name |
| `--unlock` | removed only if `check_lock` says so, the very bytes checked, one `--unlock` at a time | untouched | untouched (only read) |
| Resume after it | taken | — | the run reconciles or pauses (`attempt_uncertain`, `attempt_reconciled`) before any call |

**The rule** (`storage.check_lock`, read only). Each process file of the
task's runs: unreadable is `METADATA_UNREADABLE`; with an identity, by
`procinfo.tree_state`; without one, by the rule of earlier versions
(`may_run`: its PID, which on native Windows never shows it gone). Then the
run the lock names:

| What the lock and the system show | Runner | Verdict | Removed |
|---|---|---|---|
| Lock unreadable, empty, not a file, no valid PID | `unreadable` | `METADATA_UNREADABLE` | no |
| Lock names another task | `other_task` | `METADATA_UNREADABLE` | no |
| Native Windows, no start time on record | `no_identity` | `METADATA_UNREADABLE` | no |
| A process file unreadable | (any) | `METADATA_UNREADABLE` | no |
| The PID is alive with the recorded start time (POSIX: alive, not shown recycled); or this process | `running`, `this_process` | `ACTIVE_RUN` | no |
| Native Windows: the system did not say (access refused, no start time readable) | `unverified` | `PROCESS_TREE_UNCERTAIN` | no |
| Runner gone, a recorded process shown running or not known | `ended`, `pid_reused` | `PROCESS_TREE_UNCERTAIN` | no |
| Runner gone, every recorded process gone, the state says a run or a call was going on (status `running`, an attempt without an end, an unreadable state or record) | `ended`, `pid_reused` | `ORPHANED_LOCK` | yes; the next run reconciles before any call |
| Runner gone (its PID now another program's), every recorded process gone | `pid_reused` | `IDENTITY_MISMATCH` | yes |
| Runner gone (no process with its PID), every recorded process gone | `ended` | `VERIFIED_ENDED` | yes |

On native Windows the runner is gone only when `OpenProcess` reports no
such process, the process has exited, or it runs with another creation
time (`procinfo.state`); `pid_reused` when a process with that number runs
now. POSIX keeps the earlier rule (`_alive`, `_recycled`), except that an
unreadable lock is no longer removed: since the lock is created whole, an
unreadable one is corruption or a partial write of an earlier version, and
what it names is unknown. `UnlockRefused` carries the check; its message
(the CLI's output) names the verdict, the run ID, what is known of the
runner, each process file as a path inside the task and the next step,
never a PID. Removing a lock never settles a call, never resets a budget
and never replaces a record: the run that follows decides as any Resume,
with Steps 09, 15A and 15B.1 first.

**Named job objects.** `process._Job(named=True)` (every supervised call)
names its job `Local\PatchRondo-job-` and 32 random hex digits, refused when
that name already exists, and the process file and launch record keep it
with the session (`job`, `job_session`). `procinfo.tree_state`, once the
leader is gone and the owner is not shown running, asks the job
(`procinfo.job_state`, `OpenJobObjectW` with query access only, the handle
closed at once): not found (`ERROR_FILE_NOT_FOUND`) is `job_closed` (its
last handle closed, so the system stopped everything in it: the job was
set to do that and read back); found, `ActiveProcesses` 0 is `job_empty`,
more is `job_running`; another session (`ProcessIdToSessionId` differs: a
`Local\` name is looked up in the caller's session), an invalid name or an
error is `UNKNOWN`. A record without a name keeps the earlier inference
(the owner gone, so the job closed). This closes the case the Step 15B.2
limits name: a handle duplicated by another program keeps the job and its
processes alive, and the check now sees it.

**An ending run.** `TaskLock` notes `lock: held` and `lock: released` in
the marker of its own process (`storage._note`, best effort; a process
without a marker writes nothing). `runinfo.runtime` shows a live process
whose marker says it took the lock, while no lock exists and the status is
not final or a planned retry, as `exiting` ("Run ending", active, not
startable); one that never took it stays `starting`. The dashboard refuses
a start beside an ending run, `control` answers `run_ending` (a request
from the page that named that run is answered `ALREADY_STOPPED`
`finished`, nothing written), and "Stopped" still needs the run's final
answer. Markers of earlier versions have no stage and read as before.

**What the page is told.** `runinfo.runtime` holds no PID: the lock gives
`since`, `holder` and `run_id`, each process its state, `owned`,
`auto_resume` and `lock`; `unverified` is a count; a stale lock carries
`check` (`LockCheck.public`: verdict, removable, runner, run ID, process
files and codes). The POSIX Stop answers `{"signalled": <count>}`, the
start answer names no process, `recovery_wait_started` no longer records
the waiting process's PID, and `App._public_state`/`_public_event` leave
`supervisor_pid` out of saved events sent to the page (`state.json` keeps
them). The CLI's `release-attempt` diagnosis still names the PID of the
process file it refuses: the operator checks that process.

**Stop request files.** The dashboard writes only into a plain
`control` folder (`control._folder`: a link, a junction or another reparse
point there is refused with `control_folder_unsafe`), only to
`stop-<run ID>.json` with a validated run ID, never replacing a request the
run has not refused; the run writes its answer only into a plain folder.
The run validates the task, run ID, PID and start time itself. A request of
a run that is gone is never read by another run (each reads only its own
ID) and is never removed. The boundary is the user's account: another
program of that user can write these files and open the job by its name,
as it can change `state.json`.

**Limits.** A legacy or unsupervised agent call named by its PID alone
still keeps the lock on native Windows (nothing can show it gone); so does
a lock written without a start time there. A job of a run started in
another logon session is not looked up (`job_other_session`). A real
Claude Code or Codex call has not been held, stopped or recovered this way
(no authorized real call). A run that itself runs inside a job object
(nested jobs) was exercised on Windows 11 with real processes; Windows
versions without nested jobs were not.

- Tests: `tests/test_lock_recovery.py` (52; 6 need native Windows, 2 need
  POSIX): every verdict, the native Windows rule with the system's answers
  fixed (runs everywhere), a live runner, a runner gone, a recycled PID, a
  missing start time, unreadable and foreign locks, unreadable process
  files, a live agent after its runner, an unconfirmed job, read-only and
  repeatable checks, a lock seen only whole, the turn of `--unlock`, a lock
  changed after its check, two `--unlock` at once, a stop request of a lost
  run, the marker's stages and `exiting`, an ending run and the Stop, a
  link in place of `control`, named jobs and another session, a duplicated
  job handle and a run inside an outer job with real processes, the engine after an unlock (a lost call
  reconciled with no call or charge, a lost execution or adaptive record
  still refused, a task never recorded), and what the dashboard is told.
  29 new mutation protections (`lock:`, `status:`, `privacy:`, `stop:`),
  two earlier ones pointed at the new code (666 in all).
