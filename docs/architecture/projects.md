[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 9. Home, projects and settings

```text
<home>/settings.json            global preferences
<home>/projects.json            registry
<home>/projects/<project-id>/   state directory of a project added in 0.2
```

The engine has always worked on one directory holding `config.json`, `tasks/`,
`worktrees/`, `index/` and `empty-hooks/`. In 0.1 that directory was the whole
home. In 0.2 it is the **state directory of a project**, and the engine is
given that directory wherever it used to be given the home. Nothing in
`core.py`, `recovery.py`, `rag.py`, `gitops.py` or `storage.py` knows about
projects, which is what keeps tasks, worktrees, indexes and locks of different
projects apart: they are in different directories.

**Registry.** `projects.json` is `{"version": 1, "legacy_root": …, "projects":
[{"id", "name", "home", "origin", "added_at"}]}`. `id` is `P-` plus eight
random hexadecimal digits and never changes. `home` is relative to the home
when the state directory is inside it and absolute otherwise. The repository
path is not copied into the registry: the project's own `config.json` remains
its only source. Writes go through a read-modify-write under a short
cross-process file mutex and an atomic replace. `Workspace.add` and
`Workspace.import_home` refuse a repository or a state directory that is
already registered, and make that check twice: before the mutex, to answer
without waiting, and again on the registry read under it, because another
registration can complete between the first check and the mutex.

**Origins.** `managed`: created by `Workspace.add` under `projects/<id>/` with
the regular `initialize`, so tests start disabled and untrusted. `legacy`: a
0.1 configuration at the root of the home, registered with `"home": "."` the
first time the registry is read by the interface or by `patchrondo projects`.
`imported`: another 0.1 home registered by absolute path. Registration writes
`projects.json` and nothing else. Worktrees are never moved, because Git
records their absolute paths in the repository.

**Removal and rollback.** Removing a project deletes its registry entry. It is
refused while one of its tasks holds a lock, has a verified process attached,
or has a recorded process that cannot be verified (section 10). A
removed root project is marked so that it is not registered again by itself.
The way back from any registration is to remove the entry; the way back from
all of 0.2 is to delete `projects.json` and `settings.json`, after which a 0.1
home is exactly what it was. A registration that fails after creating a state
directory removes that new, empty directory.

**Settings.** `settings.json` holds the default developer and reviewer, the
theme, the selected project and whether setup was completed; unknown keys are
rejected. Precedence for a new task's roles: the task form, then the project's
optional `agents` section, then the global defaults. Precedence for limits: a
task's `overrides`, then the project's `config.json`. No password, token or
API key is stored anywhere by PatchRondo.

**Command line.** Without `--project`, a home with a configuration at its root
and no `projects.json` is used directly and no registry is written, so 0.1
scripts behave as before. Once a registry exists it decides, in a 0.1 home as
in any other: the selected project, or the only registered one; several
projects with none selected is an error that names `--project`, and an
unreadable registry is reported instead of being bypassed. The root
configuration is used without a registry entry only while no project is
registered. Commands that take a task ID look the task up in the registered
projects, then in a root configuration that was removed from the registry.
`init --repo` creates the 0.1 layout on a home with no registry and adds a
project on a home that has one.

# 10. Process truth and live updates

`status` in `state.json` is a checkpoint, not a process. `running` stays
written after a crash, and a `scheduled` retry plan stays written after its
supervisor is gone. The interface therefore asks two further questions.

**Who holds the lock?** `TaskLock` writes its PID and, since 0.2, the start
token of its process (`procinfo.identity`): the start time from
`/proc/<pid>/stat` on Linux, the creation time from the Windows process API,
or the start time printed by `ps` elsewhere. `procinfo.state(pid, token)`
answers `alive` only when the PID exists and its token matches, `dead` when
the PID does not exist, is a zombie, or belongs to a later process, and
`unknown` when there is no token (a lock written by 0.1), access is denied or
the probe fails.

**What is attached?** `cli.py` wraps `run` and `resume` in `runinfo.attached`,
which writes `<task>/attached/<pid>.json` with the PID, the start token and
whether automatic resume is in effect, and removes it on exit. The marker
exists while the process waits for a retry without the lock, which is the case
the lock cannot show. A marker whose process is verified gone is deleted.
Children started by this interface are also known directly.

`runinfo.runtime` combines both with the saved state into one `activity`:

| Activity | Condition |
|---|---|
| `running` | lock present, holder or an attached process verified alive |
| `running_unverified` | lock present, holder cannot be verified |
| `stale_lock` | lock present, holder verified gone |
| `interrupted` | status `running`, no lock |
| `starting` | a process is attached and has not taken the lock yet |
| `waiting_retry` | plan `scheduled`, a verified process with automatic resume attached |
| `plan_unverified` | plan `scheduled`, an attached process with automatic resume that cannot be verified |
| `plan_only` | plan `scheduled`, no process |
| `recovery_stopped`, `paused`, `blocked`, `ready`, `done` | from the saved state, with no process |

It also says what is possible: `can_start`, `can_stop` (POSIX, a verified
process; native Windows, a verified run that offers a stop channel, section
20) and `can_unlock` (POSIX, a stale lock).

**A process that cannot be verified is not taken as gone.** It is not shown as
running or waiting (`active` stays false), and its marker is never deleted on
a guess. `runtime` lists such processes in `unverified` and sets
`waiting_unverified` for `plan_unverified`. Until a person settles it, two
actions that would assume the process is gone are refused with status 409: a
second run with automatic recovery for that task, and removing its project
from the registry. A run without automatic recovery stays possible, as beside
a verified waiting process: it cancels the saved plan, and a process that is
still waiting stops when it finds the plan changed or the lock taken. The marker disappears by
itself once the process is verified gone; when it never can be (a process ID
reused by a program this user may not inspect), the task page and the refusal
indicate an unresolved identity. Preserve the marker and investigate the process.

These answers are for display and for refusing duplicate starts. They never
remove a lock: *Release lock and resume* starts `patchrondo run --unlock`, and `TaskLock` then applies its own
rule to the runner and to every recorded agent and test process (since Phase 2.5 Step 09 by the identity of a
process and what held its tree when its process file names them, section 20). On
native Windows that rule could not confirm that a process is gone before
Step 15B.3; it can now (`storage.check_lock`, section 20), and the interface
still does not offer the action there: the task page shows what `--unlock`
would find and the command to run in a terminal. *Stop* sends SIGINT to the verified
processes, which is what Ctrl+C does; a run started by the interface restores
the default interrupt handler if it inherited an ignored one. On native
Windows (since Step 15B.2) it writes a stop request that the run carries out
itself (section 20, "Stopping a run from the dashboard on native Windows").

**Reading beside a run.** The interface reads `state.json` and `.run.lock`
while a run replaces the first and deletes the second. A reader that finds a
file unreadable for a moment skips it until the next scan. The writer must not
fail instead: Windows refuses to replace or delete a file that another
process has open, so on Windows `storage.atomic_text` and the release of
`TaskLock` repeat a refused operation for up to two seconds
(`SHARING_RETRY_SECONDS`) before reporting the error. A refused save leaves
the previous file in place. Other systems allow both operations and never
wait.

**Live updates.** `live.Hub` rebuilds the view (`app.collect`) every half
second while a page is listening, at once after a write made through the API,
and on every snapshot request. State files are re-read when their time, size
or inode changed, and always while they are less than two seconds old, because
two saves can fall within one timestamp tick. Each difference from the
previous view becomes an event with the complete new value of one project,
task or global section, numbered within an `epoch` that changes when the
server restarts. `GET /api/snapshot` returns the view with its number;
`GET /api/events` then delivers later events and a heartbeat every ten
seconds. A client that asks for events the hub no longer holds, or with
another epoch, receives `resync` and loads a snapshot. With no listener and
no request for fifteen seconds the scanning thread ends. It decides that and
withdraws itself in one section under the hub's lock, the same one in which a
listener is counted and a missing thread is started, so a listener that
arrives at that moment starts a new thread. The page applies an
event only when its number is the next one, reconnects with backoff, falls
back to polling snapshots if the stream cannot be kept open, and marks the
state as last confirmed at a given time while disconnected. The stream is read
with `fetch`, not `EventSource`, so the token stays in a header.

The task page takes its header from the summary in the stream and fetches the
task's detail whenever that summary changes. Logs are read by byte offset in
slices of at most 256 kB, by an identifier taken from the task's own file
listing. The log viewer numbers each opening of a file and sends one request
at a time for it; an answer is used only if no file has been opened since its
request was sent, so a late answer cannot reach the view of another file.

---

[Next · 11. Live activity](activity.md)
