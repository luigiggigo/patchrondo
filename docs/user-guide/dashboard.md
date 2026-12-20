[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# The interface

```bash
patchrondo                         # http://127.0.0.1:8765/#token=… opens in your browser
patchrondo --port 0 --no-browser   # pick a free port and only print the link
```

The link contains a private session token; keep it to yourself. If port 8765
is in use, a free port is chosen. The page keeps the token for that browser
tab and removes it from the address bar. Closing the terminal command stops
the interface, not the runs it started.

| Section | What you do there |
|---|---|
| **Home** | Start a task: the project (or *Choose folder…* for another one), what should be done, the developer and the reviewer with their defaults, a readiness indicator and one **Start task** button. Below it, the state of Claude Code and Codex, tasks that are active, need attention, are ready or done, and recent activity. |
| **Projects** | Add a local Git repository (*Browse…* opens your system's own folder dialog, see [Choosing a folder](projects.md#choosing-a-folder); then a check before anything is registered; a folder without Git can get its first commit on request), switch project, rename, configure, or remove it from the list. Removing never deletes the repository, the tasks or the worktrees, and is refused while a task of the project is running, waiting, or has a recorded process that cannot be verified. |
| **Agents** | One card for the developer and one for the reviewer: who plays the role, a preset, the model and the effort; under *Advanced*, every other option of that CLI. Global preferences, a project's own values or a single task's, with the origin of each value in effect. *Test configuration* checks a card without starting anything. See [Agents: models and options](agents.md#agents-models-and-options). |
| **Tasks** | All tasks of the selected project, or of every project, with filters and search. |
| **Task** | Header with status, roles and iteration; the workflow *Prepare → Develop → Test → Review → Validate → Repeat / Complete*; then Overview, Criteria and checks (each criterion with who does it, who verifies it, why it is open and its evidence), Live Activity (what the agents are doing, while they do it), Execution (each agent call, budgets, progress and why the task waits, for a task recorded by Adaptive Execution; see [Execution Center](execution.md#execution-center)), Timeline (the steps the engine recorded), Logs, Tests, Review, Files changed, Handoff, Report and Advanced (the raw files). Run, Resume and Stop are here. |
| **New task** | The longer form behind *More options*: project, title, description, acceptance criteria with a preflight of what each one will take, developer and reviewer; under *Advanced*, limits for that task only. *Create and run* asks for confirmation before any agent is called. |
| **Settings** | Global preferences and, per project: default roles, workflow limits, tests, the Recovery Manager, local retrieval and the raw configuration. Every setting has a one-line explanation. |

Things worth knowing:

- **What you see is checked, not assumed.** A task is shown as *Running* only
  when its lock is held by a process the interface can verify (process ID and
  start time). A saved status of `running` with no process is shown as
  *Interrupted*; a lock whose process is gone as *Stopped unexpectedly*; and
  when the computer cannot verify a process the label says *unverified*.
- **Live.** The page loads one snapshot and then receives numbered changes. If
  the connection drops it says so, keeps showing the last confirmed state with
  its time, reconnects by itself and loads a fresh snapshot.
- **Live Activity.** While a step runs, the task page shows what the agent's
  CLI reports as it reports it. See [Live Activity](activity.md#live-activity).
- **Prepared for you, checked before any agent is called.** Every run first
  checks that the agents of the task are installed and logged in, that Git
  accepts the task's folder, and that the reviewer can read it and cannot
  write it. What can be fixed safely is fixed and checked again; anything else
  stops the task where it can resume, with one sentence and at most one
  button. See [Preparation and repairs](preparation.md#preparation-and-repairs).
- **Tests stay off until you say so.** A task that needs the project's tests
  pauses and asks on its own page: it shows the commands, wants an explicit
  tick and resumes. Neither adding a project nor *Start task* is consent. In
  *Settings → Tests* you enter one
  command per line and tick *I trust this repository*; the tick is asked again
  whenever the commands change. On Windows, use double quotes around arguments
  containing spaces; single quotes are literal characters. On Linux and macOS,
  commands use POSIX quoting rules. Commands are saved as argument arrays and
  executed without a shell.
- **Approved code is not a finished task.** A task is done when its code is
  approved and every required criterion has evidence on record. A criterion
  that needs a compiler nobody has, a download, a pull request or a check in
  another program does not go back to the developer: the task waits at
  *Validate* and says what each one needs. See
  [Criteria and checks](acceptance-criteria.md#criteria-and-checks).
- **Stopping.** *Stop* interrupts a run, or a process waiting for a retry, like
  Ctrl+C in its terminal. On Linux, macOS and WSL2 it signals the run. On
  native Windows (since November 25, 2026) it asks the run shown on the page
  to stop: the run ends its current agent or test command and everything it
  started, then pauses at its last checkpoint, and the page says *Stopping…*
  until those processes are shown ended, then *Stopped*, or *Stop not
  confirmed* when nothing could show it (the task then waits as for an agent
  call that may still be running). It is offered there for a task recorded by
  Adaptive Execution while it works, and for any run waiting for a retry;
  otherwise the page says why it is not, and Ctrl+C in the run's terminal
  still works. A page left open from an earlier run cannot stop a newer one.
- **After a crash.** If a run was killed and left its lock, the task page
  offers *Release lock and resume* once the lock's process is verified gone
  (Linux, macOS, WSL2). The engine repeats the check for every recorded agent
  and test process and refuses if one is alive. On native Windows the page shows a diagnosis. Use the
  [CLI unlock procedure](../reference/cli.md#4-run-and-inspect) only when you intend to resume. Never delete the lock manually.
- **Keyboard.** Ctrl/Cmd+K or `/` opens search and commands, `N` a new task,
  `G` then `H`/`T`/`P`/`S` goes to Home, Tasks, Projects, Settings.

The server uses only the standard library, listens on `127.0.0.1` only, rejects
foreign `Host` and `Origin` headers, accepts writes only as JSON, requires the
session token on every API call and serves the page with a strict
Content-Security-Policy and no external assets. See [SECURITY.md](../../SECURITY.md).

---

[Next · Preparation and repairs](preparation.md)
