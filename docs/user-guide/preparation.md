[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Preparation and repairs

Before the first agent call of every run, also a resumed or automatically
retried one, and again before each review (or before the pause that takes its
place while the tests are not authorized), PatchRondo checks the environment
of the task. No model is called for it and no quota is used. The task page
shows it as the first step of the workflow, *Prepare*.

| Stage | What is checked |
|---|---|
| Agents | The CLI of the developer and of the reviewer is installed and logged in (its own status command; no prompt). |
| Project | The task worktree exists and Git accepts it. |
| Safe environment | With a Codex reviewer: the folders are readable by the review sandbox and, on native Windows, the sandbox itself is asked. With a Codex developer, on native Windows: its sandbox can change the task's copy and nothing beside it. |

On native Windows the last stage runs the sandbox self-check of the installed
Codex CLI in the task worktree and compares its answers with the disk: the
working directory of a process, the folder PowerShell starts in, a file read
by absolute and by relative path, Git and its metadata, and that a canary
file is intact and no file could be created. A write counts as refused only
when the disk proves it. The command was read from the help of codex-cli
0.161.0 and confirmed by running it there; a CLI that does not list the same
options is not probed, and those checks are then shown as skipped. On Linux,
macOS and WSL2 the sandbox is not probed.

What PatchRondo repairs by itself is one thing, on Windows: the access control
lists of its own folders, so that the review sandbox can read the task's copy
of the project. It adds read access for *your* user to the `worktrees` folder
of the project, and "read attributes" to a folder of its own above it when the
sandbox could not otherwise see that the folder exists. It gives nothing to a
group, removes nothing, never elevates, never follows a link or a junction,
and leaves `tasks/`, the configuration and everything outside its home alone.
It records what each folder had before, puts it back if the repair does not
verify, and tries once per check.

Everything else is a stop with an explanation, never a workaround:

| The page says | What happened | What you can do |
|---|---|---|
| Codex cannot read the project yet | The repair could not be applied or did not help | **Repair automatically** tries again and resumes |
| Git does not trust this project folder | Git reports "dubious ownership" | **Trust this folder and continue**, after a confirmation: that folder and the task's copy are recorded as trusted for your user, never a wildcard |
| Codex cannot change the project copy yet | Windows does not let the development sandbox write in the task's copy. Seen where the state folder was created with Python 3.13 | **Allow this copy and continue**, after a confirmation: your user gets write and delete access to this task's copy only |
| Codex could not start its protected environment / The development environment is not confined | The development sandbox did not run, or it could change a file outside the copy | Nothing is sent to the developer; update the CLI or its configuration |
| An agent is not installed / Login required | The CLI is missing or logged out | Install it or run its login command, then resume |
| The review environment is not read-only | The sandbox could change files | Nothing is sent to the reviewer; update the CLI or its configuration |
| Claude ran out of turns | `error_max_turns` | Raise the limit or narrow the task; this is not a usage limit and is never retried by itself |

The sandbox is never weakened, approvals are never bypassed and tests are
never enabled to get a task through. The legacy preflight switch cannot lift the live isolation check.

---

[Next · Criteria and checks](acceptance-criteria.md)
