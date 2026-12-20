[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Command line

Use `patchrondo --help` for the installed parser. Put `--home` and `--project` before the command. Use `patchrondo COMMAND --help` for arguments.

| Goal | Commands |
| --- | --- |
| Open the interface or inspect CLI availability | `ui`, `doctor` |
| Register or select a repository | `init`, `projects` |
| Prepare and inspect work | `new`, `list`, `status`, `report`, `criteria` |
| Record a decision or a check | `authorize`, `evidence` |
| Inspect or export a portable record | `bundle verify`, `bundle export` |
| Manage a run | `run`, `resume`, [release-attempt](pause-reasons.md#inspect-an-uncertain-call) |
| Use local retrieval | [index and search](../user-guide/retrieval.md) |

```bash
git clone https://github.com/luigiggigo/patchrondo.git
cd patchrondo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
patchrondo --help
patchrondo doctor
```

On Windows with WSL2, run the Linux commands in your WSL shell. Without installing
the package, run `PYTHONPATH=src python -m patchrondo --help` from the project root.

The command and Python import package are both `patchrondo`.
Task branches use the `patchrondo/<task-id>` prefix.

## 1. Register a repository

```bash
patchrondo init --repo /absolute/path/to/your/repository
```

On a new home this creates the configuration at the root of the home, exactly
as 0.1 did. On a home that already has a project registry (because you used the
interface) it adds the repository as another project. Private task and
worktree storage is always **outside the repository**; a `--home` inside the
repository is rejected to keep private state and logs out of project files.

```bash
patchrondo projects                       # list projects: ID, name, repository, state directory
patchrondo --project shop-api list        # choose a project by ID or name
```

When a home holds several projects, commands use the one selected in the
interface unless `--project` is given. Commands that take a task ID find the
project that holds it by themselves. This also applies to a home created by
0.1 once you have added a second project to it in the interface: the project
at the root of the home is then one project among the others, not the default.
With several projects and none selected, a command that needs one stops and
asks for `--project`.

## 2. Explicitly authorize tests

Use *Settings → Tests* in the interface, or edit the project's `config.json`
(shown by `patchrondo projects`; `~/.patchrondo/config.json` for a 0.1 home).
The `tests` section must contain commands **as argument arrays** (no shell),
chosen by you for your project:

```json
{
  "enabled": true,
  "trust_acknowledged": true,
  "commands": [
    ["python", "-m", "pytest", "-q"],
    ["python", "-m", "compileall", "-q", "."]
  ]
}
```

**Do not replace the entire `config.json` with this snippet:** change only the
`tests` section. These commands execute automatically on your computer, so enable
them **only for repositories you trust**. `trust_acknowledged` is explicit consent;
it does not create an OS sandbox. Without enabled tests, the system implements
the change and then **pauses** before the review (`tests_disabled`): the
missing consent is a prerequisite, so no reviewer call is made for work that
cannot be approved. Resuming while tests are still disabled changes nothing
and calls no agent; after you enable them, Resume runs the tests and then the
review.

**Test drafting is blocked for real providers.** You can enter reviewed commands yourself. In a simulated workflow the draft request works as follows. Under the
commands field of that pause, *Ask Claude to write tests* (or *Ask Codex…*,
after the task's developer) asks for a confirmation, then requests the developer
once with the task, its handoff and the files changed so far. It writes test
files in the task's copy of the project and ends its answer with the commands
that run them. The page then lists the files that changed in that copy, read
from the files themselves, shows the developer's notes and puts the proposed
commands in the field. Nothing runs and nothing is enabled: read the commands,
tick the trust box and press *Allow tests and resume* as for commands you
typed. The tests are part of the task's changes, so the reviewer checks them
with the rest. A live draft would be a billable call, with the settings of the
task's development step and the same environment check first: it would use your
plan's quota and is never retried on its own. A failure (a usage limit, a
refused environment) is shown on the card and leaves the task as it was.
From the command line: `patchrondo run T-a1b2c3d4e5f6 --draft-tests`.

### Checks with a report

The commands of `tests.commands` are read from their exit code. A check whose
result should be read from the tests it reports, a build that must produce a
file, or a static analysis named as such go in a `verification` section beside
`tests` (edit `config.json`; *Settings → Tests* keeps the section when it
saves). This is a minimal check for a Python project that uses pytest:

```json
{
  "verification": {
    "checks": [
      {"id": "pytest", "type": "test", "report": "junit",
       "command": ["python", "-m", "pytest", "-q", "--junitxml={report}"]}
    ]
  }
}
```

PatchRondo replaces `{report}` with a new file in the task's private run
folder, so the report it reads is always the one this run wrote. More fields:

- `type`: `test`, `build`, `static_analysis` or `repository_check`;
- `min_tests` (1 by default with a report) and `required_tests`, such as
  `["tests/test_auth.py::test_expired_token", "tests/test_users.py"]`: a
  report with fewer tests, or without a pass for each required one, fails;
- `report_path`, a file inside the project, for a tool that cannot be told
  where to write; keep it ignored by Git;
- `artifacts`, such as `["dist/*.whl"]`, for a build: the files are hashed,
  and a pattern that matches nothing fails the check;
- `cwd`, `timeout_seconds` (`workflow.test_timeout_seconds` by default) and
  `criteria`, the criteria the check may give evidence for, such as
  `["AC-02"]` (it lists the record under them; it verifies nothing by
  itself);
- `"shell": true`, required for a command that starts a shell;
- `inputs`, such as `["config/local.yaml", "models/*.bin"]`: files the check
  reads that Git ignores, so they are not in the fingerprint of the task's
  files. They are hashed before and after the check (only a digest is kept);
  a change makes its earlier results stale, and a check that changes them
  while it runs gives no result. Up to 20 patterns inside the project; a link
  or a junction is never followed;
- `"same_environment": true`: the result counts only on the computer and with
  the interpreter it ran with.

Checks run under the same consent as `tests.commands`, after them, in order,
until one does not pass. With tests enabled, `tests.commands` may be empty
when `verification.checks` has a check. Each result is recorded as one of:

| Result | Meaning | Then |
|---|---|---|
| `passed` | It ran; exit code 0; with a report, enough tests, none failing, every required one passed | The review |
| `failed` | It ran and showed a defect | The review, then the developer |
| `error` | No result: no report, an unreadable or contradicting one, task files the check changed, a start that failed | Pauses with `verification_error` |
| `blocked` | Not started: program missing, start refused, not allowed, location outside the project | Pauses with `verification_blocked` |
| `timeout` | The time limit, as before | Pauses with `timeout` |

Neither `error` nor `blocked` reaches an agent: nothing was learned about the
code. Fix the cause and resume: the checks run again. A check must leave the
task's files as it found them: keep what tests generate (`__pycache__/`,
`.pytest_cache/`, reports, build output) out of the project or ignored by Git,
in `.gitignore` or in the repository's `.git/info/exclude`, which applies to
the task worktrees too. Output is saved with values that look like secrets
masked. `PATCHRONDO_VERIFICATION=0` runs `tests.commands` as versions before
the runner did, and leaves `verification` aside. The
[architecture](../ARCHITECTURE.md#16-verification-runner) has every rule.

A result is never rewritten, but it stops counting when it is no longer about
the task as it is: its files changed, the check was changed or removed, an
input it declares or its environment changed, or a file it names changed. The
ledger then gets an `invalidation` record with the cause and the checks to
run again, which the next test stage runs, under the same consent; the
reviewer is told which evidence no longer counts. A record that does not say
which configuration of its check ran (written by the runner between October
17 and November 3, 2026) is run again once. `PATCHRONDO_PROVENANCE=0` keeps
the invalidation of earlier versions (files and named files only). See
[architecture section 17](../ARCHITECTURE.md#17-provenance-and-invalidation).

Whether a task may be completed is decided by the acceptance gate, never by
the reviewer: `PASS` only with the code approved, every required criterion
verified by evidence that counts and the test results about the files as they
are. Its last decision, with the criteria it waits for and the next action,
is saved under `gate` in the task state and shown in `report.md`. What it
waits for from you pauses the task without calling an agent. A task whose
criteria are all verified pauses with `completion_refused` while
`PATCHRONDO_VERIFICATION=0` skips configured `verification` checks, or
`PATCHRONDO_PROVENANCE=0` ignores the `inputs` or `same_environment` a check
declares: put the switch back and resume, and the checks run before the task
is completed. See [architecture section 18](../ARCHITECTURE.md#18-acceptance-gate).

A complete reference configuration is in
[`examples/config.example.json`](../../examples/config.example.json). It also includes
`workflow.max_iterations`, timeouts, the maximum number of Claude turns and the
disabled-by-default `recovery` section. An optional `agents` section
(`{"developer": "claude", "reviewer": "codex"}`) sets the roles pre-selected
for new tasks of the project.

## 3. Create tasks with configurable roles

```bash
patchrondo new \
  --title "Handle JWT expiration" \
  --description "Implement the exp check with tests for expired tokens." \
  --accept "Expired tokens are rejected" \
  --accept "The test suite passes" \
  --developer claude \
  --reviewer codex
```

You can reverse the roles with `--developer codex --reviewer claude`, or provide
a longer specification with `--task-file ./requirements.md` instead of `--description`.
An `--accept` criterion may start with a tag that says what it is, as in
`--accept "[manual] Tried in the game"` or `--accept "[optional] ..."`; see
[Criteria and checks](../user-guide/acceptance-criteria.md#criteria-and-checks).
`--developer-model`, `--developer-effort`, `--reviewer-model` and
`--reviewer-effort` set the model and effort of this task only; everything
else comes from the [agent settings](../user-guide/agents.md#agents-models-and-options) of the
project and of the home.

The command returns an ID such as `T-a1b2c3d4e5f6` and creates a Git worktree on
the `patchrondo/<task-id>` branch.

## 4. Run and inspect

Use `status`, `report` and `list` to inspect saved tasks. In this source a run or resume that needs a live model will stop before inference.

```bash
patchrondo run T-a1b2c3d4e5f6
patchrondo status T-a1b2c3d4e5f6
patchrondo report T-a1b2c3d4e5f6
patchrondo list
```

If an agent reaches a quota, times out or is interrupted, the task becomes
`paused`. Resume after addressing the cause:

```bash
patchrondo resume T-a1b2c3d4e5f6
```

Claude's `error_max_turns` is a turn limit, separate from account quota. An eligible [adaptive continuation](../user-guide/adaptive-execution.md) may follow. Otherwise inspect the frozen limits before planning a smaller task. Quota recovery cannot raise those limits.

A run that stops while preparing (see
[Preparation and repairs](../user-guide/preparation.md#preparation-and-repairs)) pauses with the kind of
the problem, for example `sandbox_access_denied`, `git_dubious_ownership` or
`cli_missing`, before any agent is called. `patchrondo status` shows the
record of the check under `environment`; `resume` checks again.

A task whose code is approved while required criteria are open pauses at the
`validate` phase with `awaiting_validation` or `awaiting_authorization`. No
agent is called there:

```bash
patchrondo criteria T-a1b2c3d4e5f6                       # each criterion, who verifies it, why it is open, its evidence
patchrondo criteria T-a1b2c3d4e5f6 --check               # look at this computer and at the evidence again first
patchrondo authorize T-a1b2c3d4e5f6 AC-04 --grant        # or --deny; nothing is run either way
patchrondo evidence T-a1b2c3d4e5f6 AC-04 --summary "Opened the pull request" --reference https://example.com/pull/7
patchrondo evidence T-a1b2c3d4e5f6 AC-03 --summary "Built the archive" --artifact dist/release.zip
patchrondo resume T-a1b2c3d4e5f6                         # completes the task once every required criterion is verified
```

An evidence bundle of a task, from the command line as from the
[Verification Center](../user-guide/verification.md#verification-center); no model is called:

```bash
patchrondo bundle export T-a1b2c3d4e5f6                  # summary bundle, written in the current folder
patchrondo bundle export T-a1b2c3d4e5f6 --detailed -o evidence.zip  # with masked logs; never replaces a file
patchrondo bundle verify evidence.zip                    # exit 0 intact, 1 incomplete, 2 modified, 3-5 not checkable
```

To let the same process wait for a usage limit to reset and retry by itself, see
[Automatic quota recovery](../user-guide/recovery.md#automatic-quota-recovery-opt-in). It is disabled by
default.

If the Python process was killed abruptly and left a `.run.lock`, **first confirm
that no other run is active**, then use
`patchrondo resume T-a1b2c3d4e5f6 --unlock`. The lock is not removed if a recorded
runner, agent or test PID is still active, or if what a recorded agent or test
process started may still be running (on POSIX, a member of its process group;
since November 10, 2026 a process file that names the process's identity is
read by that identity, and one that names a job object is gone only when the
run that held the job is gone too). On POSIX a lock whose PID now belongs to
another program is not taken for the runner.

Since November 25, 2026 (Step 15B.3) `--unlock` works on native Windows too:
the lock is removed only when the run that took it is shown gone by its
process number and start time (a number alone is never enough there), and
every process recorded in the task's runs is shown gone. An agent call held
by a named job object is gone once the job no longer exists or holds no
process. When that cannot be shown, `--unlock` keeps the lock and prints why:
the verdict (`ACTIVE_RUN`, `PROCESS_TREE_UNCERTAIN`, `METADATA_UNREADABLE`,
…), the run the lock names, each process file it found (inside the task
folder; the file holds the process number) and what to do. A lock that
cannot be read is preserved on every system. Keep the task directory intact and seek help. The dashboard shows the
same diagnosis on the task page and does not release locks on native
Windows.

Statuses: `ready`, `running`, `paused`, `done`, `blocked`.
Phases: `develop`, `test`, `review`, `validate`, `complete`.
`blocked` means the review returned `BLOCKED` or the iteration limit was reached:
review the report and scope a follow-up task. Preserve the original state.

---

[Next · Loop behavior](../user-guide/workflow.md)
