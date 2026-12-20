[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 12. Environment check, reviewer preflight and repair

A run used to learn that its environment was wrong from a failed agent call.
Now it checks first. Nothing below changes how a step is started or judged,
and none of it calls a model.

**Where it runs.** `run_task` calls `_environment` under the task lock: once
after the run is marked `running` and before the loop, and again in the
review phase after the test context was checked and before `review_started`.
When the tests are not enabled there is no review: `_test_stage` then makes
that second call itself, after saving the skipped tests and before it raises
`tests_disabled`, so an access problem of the reviewer is reported first and
is not found only after the consent.
That holds for a first run, a resume, a run after a crash and an automatic
quota retry alike, because they are all `run_task`. One example that checks
nothing is a resume of a `tests_disabled` pause while the tests are still not
enabled: it returns the saved state. The second call passes
`reviewer_only`: the agents stage is not repeated, and a ready record is
returned as it is while its `signature` still holds. The signature is a digest
of the platform, the reviewer, the worktree path, the identity of the Codex
executable (path, size, modification time) and the access lists of the folders
the policy covers. A record that is not ready, or was made with simulated
providers when the run is real, is never reused.

**Live and simulated calls.** `core._callers` treats both a default adapter and an explicit `OfficialCLI` as live unless `providers.execute` is replaced. It supplies a manager for live calls even when the legacy preflight switch is off. Live isolation refusal takes precedence over cached readiness, login and sandbox probes. The adapter also refuses direct calls.

Simulations skip real probes. `providers.probe` permits only the exact `PROBES` list and the Codex sandbox self-check. A skipped probe supplies no proof.

**Stages** (`environment.Manager.check`), stopping at the first problem:

| Stage | Checks | Problem codes |
|---|---|---|
| `agents` | `cli.capabilities` before any reuse or probe | `capability_isolation_unverified` |
| `agents` | `cli.<provider>` for the developer and the reviewer: installed, logged in | `cli_missing`, `authentication` |
| `project` | `git.ownership`: `git rev-parse HEAD` in the worktree | `git_dubious_ownership` (any other Git failure is raised as before) |
| `sandbox` | `acl.worktree` (Windows), then the nine probe checks | `sandbox_access_denied`, `sandbox_cwd_unavailable`, `sandbox_not_read_only`, `sandbox_unverified`, `sandbox_unavailable`, `sandbox_git_failed` |
| `sandbox` | the three `develop.*` checks of a Codex developer | `sandbox_write_denied`, `developer_sandbox_unavailable`, `developer_sandbox_not_confined` |

A login that the status command could not confirm either way does not stop the
run. The sandbox stage applies to a Codex reviewer and, since December 20,
2026, to a Codex developer. Claude Code is limited by its tool list and has no
operating-system sandbox to probe. Before a review the developer is not
probed again: the results of its own check stay in the record.

**The record.** Saved by the engine in `state.json` under `environment`, with
the pause, whatever the outcome:

```text
status                ready | repairable | blocked   (checking while a check runs)
error_kind, cause     stable code of the problem and the exact finding behind it
message               one sentence for a person; no system error text
provider, repair      the CLI concerned; the repair that addresses the problem
repair_available      a repair exists that was not applied, or can be tried again
repair_applied        a repair was applied during this check
requires_user_action  nothing more happens until the user acts
checks                [{id, stage, label, status: passed|failed|skipped, detail}]
                      cli.<provider> also has version, the line its CLI printed
repairs               [{repair, at, outcome, changed: [{path, added, previous_sddl, …}], error}]
signature, live       what a reuse depends on
```

`last_error` gets the same `kind` and `message` and `"source": "environment"`,
through the pause path every other failure takes: `_failure`,
`recovery.on_failure` (a non-quota failure schedules nothing) and the report.
History gets `environment_repaired` and `environment_blocked`; a check that
finds nothing to do adds no event. The activity journal gets an attempt with
the role `environment` when the check is live, repairs something or finds a
problem. While a stage runs, the record is `{"status": "checking", "stage":
…}`; if the check cannot finish, the record saved before it is put back, so an
unfinished check is never read as a result.

**The preflight probe.** On native Windows, and only when the help of the
installed CLI lists the options, `preflight.Sandbox` runs

```text
codex sandbox -P :read-only --include-managed-config -C <worktree> -- powershell.exe -NoProfile -NonInteractive -EncodedCommand <base64>
codex sandbox -P :read-only --include-managed-config -C <worktree> -- cmd.exe /d /u /c cd
```

The syntax is the one printed by `codex sandbox --help` of codex-cli 0.161.0
on native Windows, read and run there on October 11, 2026. The first command
is the shell an agent's commands run in; the second is a plain process, whose
directory is the one the sandbox gave it. Both are argument arrays. Paths
reach PowerShell only inside an encoded script, as single-quoted literals with
every quote character PowerShell recognizes doubled; a path with a control
character is refused. That sandbox starts PowerShell in constrained language
mode, so the script calls cmdlets only, compares paths itself and answers in
ASCII lines `PR key=value`.

| Check | Passed when |
|---|---|
| `sandbox.start` | the script printed its begin and end marker with the token of this probe |
| `process.cwd` | the plain process reports the worktree (skipped when it could not be read) |
| `shell.cwd` | PowerShell's location equals the worktree |
| `read.absolute`, `read.relative` | the first line of the worktree's `.git` link file, read both ways, equals the one on disk |
| `git.run` | `git rev-parse HEAD` exits 0 with the commit Git names outside the sandbox |
| `git.metadata` | `git status --porcelain` exits 0 from the shell's own directory |
| `write.canary` | a file PatchRondo created beside the worktree was seen, overwriting and deleting were attempted, and afterwards it is byte for byte what was written |
| `write.create` | creating a file in the worktree was attempted and no such file exists |

The canary lives in `<state>/worktrees/.patchrondo-preflight-<token>/`, so the
worktree's Git status is not disturbed; it is removed afterwards, and one left
by a probe that died is removed by a later probe. What the script prints about
its writes is not evidence: `sandbox_not_read_only` is decided by the files,
and `sandbox_unverified` means that no refusal was demonstrated. The target
repository's tests are never run by a check.

**The developer's probe.** The same command with the profile `:workspace`,
which is what `codex exec --sandbox workspace-write` uses, runs one script
(`preflight.write_script`, run with codex-cli 0.161.0 on native Windows on
December 20, 2026):

| Check | Passed when |
|---|---|
| `develop.start` | the script printed its begin and end marker with the token of this probe |
| `develop.write` | a new file in the worktree holds the line it was created with and the line added to it |
| `develop.outside` | a file beside the worktree was seen by an attempt to overwrite it and is what PatchRondo wrote |

The disk decides here too. `developer_sandbox_not_confined` wins over the
other results, also when the script did not finish. The probe's file is
removed afterwards; one left by a probe that died is removed by a later one
only if its name and its content are the probe's.

**Access policy on Windows** (`winacl.py`). Measured with codex-cli 0.161.0
and `[windows] sandbox = "unelevated"`: the restricted token of the read-only
sandbox reads where the list names the user, Users, Authenticated Users or
Everyone, and not through OWNER RIGHTS; and for the shell to make a folder its
location, the attributes of every folder on the way must be readable, which
they are when the folder's own list says so or its parent can be listed.
Python 3.13.3 gives a `mkdir(mode=0o700)` directory a protected list of SYSTEM,
Administrators and OWNER RIGHTS; Python 3.11.3 does not restrict it.

| Folder | Entry added for the current user's SID, when missing |
|---|---|
| `<state>/worktrees` | read and execute, inherited by files and sub-folders |
| the worktree, when its list does not inherit | the same |
| the state directory; `projects` and the home of a multi-project home | read attributes, on that folder only, and only when its parent cannot be listed |

| the worktree of one task, only after the user confirmed it | read, write and delete, inherited by files and sub-folders |

The last row exists for a Codex developer. Measured on December 20, 2026 with
codex-cli 0.161.0 and Python 3.13.3: without that entry the `:workspace`
sandbox could write nothing; with it, it wrote in that worktree, not in
another task's and not in `tasks/`, and the reviewer's `:read-only` sandbox
still wrote nowhere. The mask has no right to change the owner or the list.

Nothing else is written: no entry for a group, no change to an existing entry,
no deny entry removed, no folder above the home, no elevation. "Read
attributes" opens neither content nor listing, so private files stay
unreadable from the sandbox. A folder is managed only if it is reached from
the state directory without a symbolic link, junction or other reparse point,
and the worktree is directly inside `worktrees`. `repair` reads each list,
records it (SDDL and whether it is protected) before changing it, verifies the
result, and puts every recorded list back when a step fails or the result does
not verify; running it again writes nothing. `initialize` and `Workspace.add`
apply the same to a new home or project, so a worktree created later inherits
its access.

**Repairs** (`repair.py`). `acl` is the only repair in `AUTOMATIC`. It is
applied when the lists say `missing`, once per check, and the stage is checked
again. If the sandbox still refuses although the lists grant reading, there is
nothing left that the policy allows: the record is `blocked`. `git_trust` runs
only when the caller passes it in `confirmed`, which only the interface does,
after the user confirmed it for that task: `git config --global --add
safe.directory <folder>` for the project's repository and the task's worktree,
skipping what is already listed and never writing a wildcard. `acl_write`, the
last row above, has the same rule: the sandbox must have refused the write,
the access list must lack the entry, and the user must have confirmed it for
that task. It is made once per check, and the sandbox is asked again.
`sandbox_write_denied` with a deny entry, an unmanaged folder or a list that
already allows writing has no repair.

**The interface.** `POST …/tasks/<id>/repair` runs the same check in the
server process, under the task lock, with `confirm` limited to `git_trust`
and `acl_write` (`app.CONFIRMABLE_REPAIRS`),
saves the record and its events, and starts the run when `resume` is true and
the record is ready. `POST /api/projects/<id>/start` is `new_task` followed by
`start_run` under one request ID. The page shows `task.environment` and
`task.error_category` from the summary; the *Prepare* step is `current` only
while the saved record is `checking` and the backend verifies a running
process.

**Limits.** The sandbox is probed on native Windows only; on Linux, macOS and
WSL2 the sandbox checks are skipped. A developer set to `read-only` or
`danger-full-access` is probed with `:workspace` all the same, and additional
folders are not probed. The probe reflects the
Codex configuration at that moment. A CLI with another `codex sandbox` syntax
is not probed until its form is read from that CLI and added. Access lists
inside the user's repository, including its `.git` directory, are never
changed: a repository the sandbox cannot read is reported, not repaired.

---

[Next · 13. Agent settings](providers.md)
