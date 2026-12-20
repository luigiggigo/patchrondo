[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Security and practical limitations

1. **No shell for orchestrated commands.** Python uses `subprocess.Popen([...], shell=False)`; test commands are argument arrays, not shell-interpreted strings.
2. **Claude developer:** `--restricted --safe-mode --strict-mcp-config --permission-mode dontAsk --tools Read,Glob,Grep,Edit,Write --allowedTools ... --disallowedTools mcp__*`. No Bash or MCP tools are authorized. **Claude reviewer:** only `Read,Glob,Grep`, with the same restricted mode. Output is requested with `--output-format stream-json --verbose` for [Live Activity](activity.md#live-activity): that changes what is printed, not what is allowed.
3. **Codex developer:** `codex --ask-for-approval never exec --json --sandbox workspace-write` (`--json` only makes Codex print its activity as events). **Codex reviewer:** `read-only` sandbox. The runner does not use `--yolo`, approval bypasses or `danger-full-access`. Codex can execute commands allowed by its sandbox: prompt instructions do not disable tools, and effective external access is unverified even with the required `--ignore-user-config` flag.

   These are the commands without [agent settings](agents.md#agents-models-and-options). Settings add a model and options to them; the reviewer's read-only limits and Claude's `--restricted` never change, and what widens the developer (`danger-full-access` included) is applied only after your explicit acknowledgement for that role.
4. **Separate worktree:** the main repository is not edited; no automatic commit, push or merge. Worktree creation disables Git hooks for the checkout command, but **does not create an OS sandbox** or prevent every possible effect of external Git configuration.
5. **Credentials:** prompts are sent through stdin, not shell arguments. State has private permissions on POSIX; the child environment removes several API key/secret/token variables. Local CLI credentials remain managed **by the CLIs**, not the orchestrator. Keep secrets out of the repository: file access and test scripts could expose them.
6. **Test execution:** unlike sandboxed agent tools, test commands run **on the host with your permissions**. A malicious repository can execute arbitrary code through its test suite. For untrusted code, run **the entire orchestrator inside an isolated VM/container**, without production credentials and with appropriate network/firewall settings.
7. **Billing and limits:** subscriptions have quotas and may support additional usage billing. The loop stops on rate limits, timeouts, errors, `BLOCKED` or the maximum iteration count. Nothing polls for quota availability. With the opt-in [automatic quota recovery](recovery.md#automatic-quota-recovery-opt-in), a waiting process retries a usage-limit pause a bounded number of times; every retry uses plan quota.
8. **Fallible LLM review:** the JSON schema checks structure, not review accuracy. Require human review before integrating changes into main or production.
9. **Sensitive logs:** logs and handoffs may contain confidential project data. They are saved locally with private permissions; protect backups and disk storage, and do not share `~/.patchrondo`. The activity journal holds agent messages, command lines, file paths and excerpts of command output; masking of values that look like credentials is best effort, not a guarantee.
10. **Output and processes:** stdout/stderr are captured in temporary files and bounded in memory. Disk use remains proportional to output until the timeout. On POSIX, timeouts terminate the process group. On native Windows the project's checks run in a job object, which a timeout ends with everything they started; an agent CLI of a task recorded by Adaptive Execution runs in a job object too (since November 10, 2026), created suspended and resumed only once it is recorded, which stops everything it started when the run ends however it ends; other agent CLIs are terminated alone, so WSL2 remains recommended. If Windows refuses to put a check in a job object, the check still runs but is terminated alone: its evidence record says `child_only`, and a timeout's message says that what it started may still be running. On POSIX, if the system refuses the last signal to the check's process group for two seconds (macOS does while what is left of the group has exited and is not yet reaped), the check is still a timeout, never a refused start: its record says `kill_refused` and its message says that what it started may still be running. An agent step, or a command of the test stage before checks (`PATCHRONDO_VERIFICATION=0`), stopped that way says it too, in the message of the pause and on a last line of its log marked `[PatchRondo]`.
11. **Windows access control lists:** POSIX private permissions are not translated into Windows lists. On Windows the privacy of the state directory is whatever Python gives a directory made with mode `0o700`: measured on October 11, 2026, owner-only with Python 3.13.3 and inherited from the parent folder with Python 3.11.3. PatchRondo changes lists in one place only, described under [Preparation and repairs](preparation.md#preparation-and-repairs): read access for your own user on the `worktrees` folder, and "read attributes" on a folder of its own above it. A Codex reviewer's read-only sandbox reads what your user may read by name on the whole disk; that is the design of that sandbox, not something PatchRondo widens.
12. **The interface is local and single-user.** It is bound to the loopback interface and protected by a session token, but anyone who can read that token (your terminal output, your browser tab) can create tasks, change settings and start runs with your accounts. A repository does not become trusted by being added: its tests stay disabled until you enable them for it.

## Final integration

The result stays in the Git branch and worktree. Example, **after human review**:

```bash
cd ~/.patchrondo/projects/P-1a2b3c4d/worktrees/T-a1b2c3d4e5f6   # the task page shows and copies this path
git status --short
git diff
# Review any untracked files, then:
git add -A
git commit -m "Implement feature"
# In the main repository, when ready:
cd /path/to/repository
git merge patchrondo/T-a1b2c3d4e5f6
```
