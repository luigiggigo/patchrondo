[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 16. Verification runner

Before this, the test stage ran the entries of `tests.commands` one after the
other, read each from its exit code, and put the results in the ledger after
the last one ended. A report was never read, an infrastructure error was a
failure of the code, a command that rewrote the task's files was recorded as
having passed on the files it left, the output was kept unmasked, and a run
again in the same iteration replaced the log an earlier record named.
`verification.py` keeps that stage and its consent and changes how a check
is run, read and recorded. No model runs or reads anything here: the runner
is plain Python, and an agent can neither start a check nor write a result.

## Data

A check is a `verification.Check`, built only from the validated project
configuration. The entries of `tests.commands` are checks named
`command-1`, `command-2`, … of type `test`, read from their exit code, as
before. More checks go in a top-level section of `config.json`, next to
`tests`, which the interface keeps when it saves the test settings:

```json
{
  "verification": {"checks": [
    {"id": "pytest", "type": "test", "report": "junit",
     "command": ["python", "-m", "pytest", "-q", "--junitxml={report}"],
     "min_tests": 1, "required_tests": ["tests/test_api.py::test_expired_token"], "criteria": ["AC-01"]},
    {"id": "ruff", "type": "static_analysis", "command": ["ruff", "check", "."]},
    {"id": "wheel", "type": "build", "command": ["python", "-m", "build", "--wheel"], "artifacts": ["dist/*.whl"]}
  ]}
}
```

| Field | Meaning |
|---|---|
| `id` | 1–40 letters, digits, `.`, `_`, `-`; unique; `command-<n>` is reserved for `tests.commands` |
| `type` | `test`, `build`, `static_analysis`, `repository_check`; a `build` check proves a build (`capabilities.check_covers`) |
| `command` | An argument array, started without a shell. A program that runs its arguments as a script (`sh`, `bash`, `cmd`, `powershell`, `pwsh`, `wsl`, …) needs `"shell": true` |
| `cwd` | A folder inside the task's copy of the project, `.` by default |
| `timeout_seconds` | 1–86400; `workflow.test_timeout_seconds` by default, so a task's override applies |
| `report` | `junit`: the result is read from a JUnit XML report |
| `{report}` / `report_path` | Where the report is written: `{report}` in an argument is replaced with a new path in the task's private run folder; `report_path` is a file inside the project, for a tool that cannot be told where to write |
| `min_tests` | With a report: fewer test cases fail the check; 1 by default |
| `required_tests` | With a report: tests, classes, modules or suites that must be in it with a pass and no failure (`tests/test_api.py::test_x`, `tests.test_api.TestA`, a suite's name) |
| `artifacts` | Patterns inside the project; a passing check hashes the files they match, and fails when one matches none |
| `criteria` | Criteria this check may give evidence for. Naming one proves nothing: it lists the record under the criterion on the page, and is kept for the acceptance gate of a later step |

`validate_config` refuses an unknown field, a location that is absolute, has
a drive, `..` or a `:`, a report nobody is told to write, `min_tests` or
`required_tests` without a report, and a check named twice, so an invalid
check never reaches the disk from the interface and never runs. With tests
enabled, `tests.commands` may be empty when `verification.checks` has a check.

## Running

`core._test_stage` runs `verification.checks(cfg)`, `tests.commands` first,
in one run named `<iteration>-<8 hex>`, until the first check that does not
pass, as before. For each check the runner:

1. refuses it before anything starts (`blocked`) when it is not one of the
   checks of the configuration, when `tests.enabled` and
   `tests.trust_acknowledged` are not both true, when it starts a shell it
   does not allow (`tests.commands` entries keep the behavior they always
   had), or when its folder or report location is not inside the project or
   goes through a link or a junction (`winacl.is_reparse_point`, then
   `resolve`);
2. takes a snapshot of the task's files (`verification.snapshot`): the
   commit, the branch, the Git directory of the worktree, whether it is
   dirty and how many entries `git status` lists, and `gitops.fingerprint`.
   The commit alone never says that two copies are the same;
3. starts the command with `process.execute(..., tree=True)` through the
   engine's own `execute`, so the tests that replace it still do. On POSIX
   the process group, and on native Windows a job object (`process._Job`),
   stops everything the command started when it times out or the run is
   interrupted. The result says which held them (`process.Result.process_tree`:
   `process_group` or `job_object`), and the record keeps it as
   `check.process_tree`. When Windows refuses to put the child in a job
   object, the check still runs and is judged as before, but as
   `child_only`: stopping it stops it alone, and the reason of a timeout
   says that what it started was not stopped and may still be running.
   On POSIX the last SIGKILL to the group (`process._kill_group`) is
   settled only by the system: the signal reaching the group, or ESRCH (no
   such group is left). EPERM settles nothing, since macOS answers it while
   the last members are zombies not yet reaped, so the call is repeated for
   `process.GROUP_SECONDS` (2 s). A group still refused then is a timeout
   all the same, never a refused start: `process.Result.kill_refused`, kept
   as `check.kill_refused`, and its reason says that what it started may
   still be running. Its result in the task state carries `kill_refused`
   too, so the message of the pause (`Tests timed out; ...`) adds the same
   sentence (`process.KILL_REFUSED`);
4. writes its output to `runs/iteration-NNN/<run>-test-NN.log` after
   masking the values of this process's variables named like secrets
   (`known_secrets`) and what `activity.redact` recognizes; the task state
   keeps the last 6000 characters;
5. takes the snapshot again, and judges.

| Observed | Result | `check.error.kind` |
|---|---|---|
| The time limit | `timeout` (an error, written as before) | `timeout` |
| A signal ended it (POSIX) | `error` | `killed` |
| The task's files changed between the two snapshots | `error`, naming up to 20 entries `git status` lists | `workspace_modified` |
| Git answered before and not after | `error` | `snapshot_unavailable` |
| No report; a link; larger than 32 MiB; not XML; a document type; not JUnit | `error` | `report_missing`, `report_invalid`, `report_unsafe` |
| A `report_path` file that is the one from before the run (size, time and SHA-256 equal) | `error` | `report_stale` |
| Suites that declare more failures or errors than their test cases show; another number of tests while none fails; exit 0 with failing cases; a nonzero exit with none | `error` | `report_inconsistent` |
| Failing test cases and a nonzero exit; fewer than `min_tests`; a required test absent or without a pass; an artifact pattern that matches nothing; a nonzero exit without a report | `failed` | |
| Everything else | `passed` | |
| The program is not there, or the system refused to start it (never a refusal to stop it) | `blocked` | `not_found`, `permission_denied` |
| A start that failed otherwise | `error` | `start_failed` |

`parse_junit` reads the report with `xml.parsers.expat` and refuses a
document type declaration before an entity can be defined, so nothing is
expanded and nothing outside the file is fetched; it bounds the size, the
depth (64) and the test cases (200,000). Counts come from the `testcase`
elements, a case with a `failure` and an `error` counting once for each, as
pytest writes a test that fails and then errors in its teardown. What the
suites declare is only compared with them. `judge_report` and `judge_exit`
read nothing but their arguments.

A report written to `{report}` is read where it is; one read from
`report_path` is copied beside the log, to a name of this run only. The copy
and every artifact are hashed into `artifacts`, so the record is invalidated
when one of them changes or disappears (section 17). A report
inside the project must be ignored by Git, or the run changed the task's
files.

The result is appended to the ledger as soon as it is known, before the
next check starts and before the stage returns. An interruption records
nothing about the check it stopped, and a ledger that cannot be written
stops the run with the error: no result exists that the ledger does not
hold.

## The record

```json
{"kind": "command", "executor": "runtime", "result": "passed", "exit_code": 0, "criteria": ["AC-01"],
 "command": ["python", "-m", "pytest", "-q", "--junitxml=…/runs/iteration-001/3f9c2a1b-test-01.junit.xml"],
 "covers": ["tests"], "run": "001-3f9c2a1b", "of": 2, "fingerprint": "<before the check>", "base": "…", "scope": "code",
 "log": "iteration-001/3f9c2a1b-test-01.log", "log_sha256": "…",
 "artifacts": [{"path": "…/3f9c2a1b-test-01.junit.xml", "sha256": "…", "size": 1234, "mtime_ns": 0}],
 "check": {"version": 1, "id": "pytest", "type": "test", "adapter": "junit", "index": 1, "cwd": ".", "timeout_seconds": 180,
           "started_at": "…", "finished_at": "…", "duration_ms": 2140,
           "environment": {"id": "H-…", "system": "Windows", "release": "11", "machine": "AMD64", "python": "3.13.3", "wsl": false},
           "process_tree": "job_object",
           "snapshot": {"before": {"available": true, "head": "…", "branch": "patchrondo/T-…", "git_dir": "…", "dirty": true,
                                   "changes": 1, "fingerprint": "…", "worktree": "…"}, "after": {"…": "…"}, "changed": false},
           "report": {"format": "junit", "path": "iteration-001/3f9c2a1b-test-01.junit.xml", "sha256": "…", "source": "{report}",
                      "suites": 1, "counts": {"tests": 12, "passed": 11, "failed": 0, "errors": 0, "skipped": 1}},
           "reason": "12 tests: 11 passed, 1 skipped", "error": null}}
```

| Field asked for | Where it is |
|---|---|
| `evidence_id` | `id` (`E-0001`, `E2-0001` after a restart), numbered by the ledger |
| `schema_version` | `version` of the record, and `check.version` of what the runner observed |
| `task_id`, `criterion_ids` | The ledger is the task's own file; `criteria`, as candidates |
| `verification_id`, `run_id`, `type` | `check.id`, `run`, `check.type` |
| `source` | `kind` `command` with `executor` `runtime`: only the runtime writes it (`evidence.EXECUTORS`) |
| `status` | `result`; `verification.status_of` gives the typed `Status` (`timeout` is `ERROR`) |
| `repository_revision`, `workspace_snapshot` | `check.snapshot.before.head`, `check.snapshot`; `fingerprint` binds the record to the files before the check |
| `command`, `exit_code` | `command` as it ran, `exit_code` (none when it never started) |
| `started_at`, `finished_at`, `duration_ms` | In `check`, to the millisecond, UTC |
| `environment_id` | `check.environment.id`: a digest of the system, the interpreter and the computer's name, which is not kept |
| (not asked for) | `check.process_tree`: `process_group`, `job_object` or `child_only`; absent from records written before it, `null` when the command never started |
| (not asked for) | `check.kill_refused`: `true` when, stopping the check on POSIX, the system refused the last SIGKILL to its group until the end; absent from records written before October 18, 2026 |
| `artifacts`, `error` | `log`, `log_sha256`, `artifacts`, `check.report`; `check.error.kind` and `check.reason` |
| (not asked for) | `check.config_sha256`: the digest of `Check.identity`; `check.inputs` and `check.same_environment` for a check that sets them; absent from records written before November 4, 2026 (section 17) |

`stale` is reserved in `verification.STALE`: no version writes it as a
result. Whether evidence can still be used is its validity
(`provenance.Validity`, section 17), and evidence that stopped counting is
named by an `invalidation` record.

## In the loop

The `tests_started` event names the run (`run`) and is saved before the
first check starts; `tests_completed` names it again with the records it
wrote (`evidence`). A run with a start and no completion in the history is
one whose outcome is not known, and none of its checks counts unless its
record is in the ledger. No new event exists, so the loop's sequence of
events does not change. The journal's `test` events name the check and,
at the end, its record.

`state["tests"]` keeps, for each check, what it kept before (`command`,
`status`, `returncode`, `log_file`, `output_tail`) and `check`, `type`,
`evidence`, `duration_ms`, the reason as `message` when it did not pass and
the report's `counts`. The reviewer reads that list under its heading, told
that the developer's word about tests is a claim; the evidence it is shown
is built from the ledger each time (`verification.describe`), and the
developer reads the list in `feedback.md`.

| After the run | The task |
|---|---|
| Every check passed | Goes to the review, as before |
| A check failed | Goes to the review, which cannot approve it, then to the developer, as before |
| `timeout` | Pauses with `timeout` at `test`, as before |
| `error` | Pauses with `verification_error` at `test`: no agent is told |
| `blocked` | Pauses with `verification_blocked` at `test`: no agent is told |

A Resume runs the checks again: a check is meant to be repeatable, and its
earlier records stay. A criterion whose proof is a run that gave no result
is `PENDING` with the reason, not `FAILED`: nothing was learned about the
code. The test context of a task (`_test_context`) gains `checks`, the
identity of each configured check, only when there is one, so the context
saved by an earlier version stays equal and a changed check makes the saved
results stale. A quota pause after the tests keeps them: the review resumes
on the same records.

`PATCHRONDO_VERIFICATION=0` runs `tests.commands` as the versions before
this one did, and records them after the last one ends; the
`verification` section is then not run, and a task that has nothing else
pauses with `configuration`. A command it stopped whose group the system
refused the last signal (`process.stop_refused`) says so, with the sentence
of `process.KILL_REFUSED`, on a last line of its log marked `[PatchRondo]`,
in the text of its journal event, in its saved result (`message`,
`kill_refused`) and in the message of the pause. An agent step stopped that
way says it in the message of its timeout and on a last line of
`<role>.stderr.log`. The kind of the failure (`timeout`), the checkpoint and
the events stay those of any timeout; without the flag nothing changes.

## Limits

- The command under test runs with the user's rights. It can print what it
  likes and write any report where it is told to. The runner reads a report
  only from where this run was told to write it, refuses one left from
  before, compares it with the exit code and refuses a run that changed the
  task's files; a test suite written to forge a passing report can still
  do it, and the review of its changes is what finds that. Nothing here is a
  signature.
- Masking is best effort: the values of this process's variables named like
  secrets, and the shapes `activity.redact` knows. A secret printed in
  another shape stays in the log, which is private to the user.
- The snapshot needs Git. Without it the record says which facts are
  missing, binds itself to no files and so never counts for the task's
  files. Ignored files a check does not declare in `inputs`, and
  submodules that were never initialized, are outside the fingerprint.
- `report_path` names one file. A tool that writes one report per module
  (Maven Surefire) needs a single merged file.
- Required tests are matched by name, never by what they test.
- On native Windows a child that starts before it is put in the job object,
  or a process that leaves the job, is not stopped with it. A check that no
  job object could hold (`child_only`) is stopped alone; its record says so,
  and a timeout's reason says that what it started may still be running. An
  interruption records nothing, so it cannot say so. Agent CLIs are still
  stopped alone, as before.
- On POSIX a process that leaves the command's process group is not
  stopped with it. A member the user may not signal is not either: the
  system reports it only when no member at all could be signalled
  (`kill_refused`). A refusal that lasts beyond `GROUP_SECONDS`, such as a
  zombie that macOS reaps later, is reported as one too, although nothing
  may be left running. Agent steps and the test stage before checks
  (`PATCHRONDO_VERIFICATION=0`) report it too (October 18, 2026). The test
  call of a model (`OfficialCLI.verify`) and the probes of `doctor` and of
  the environment check do not.
- The runner is not a sandbox. A check runs on the host with the user's
  rights: it can read and write what the user's account can, use the
  network, and find credentials on disk or in the user's tool
  configuration. `process.safe_env` removes secret-named variables from its
  environment; that only keeps them from being handed over. The consent
  (`tests.trust_acknowledged`) records that the user trusts the repository;
  it isolates nothing. A repository that is not trusted needs an isolated
  environment (a virtual machine or container, without production
  credentials) before its checks are allowed to run. A dedicated sandbox
  for tests is only a proposal in [ROADMAP.md](../ROADMAP.md), not implemented
  and not a release commitment.
- Nothing marks a check as unrepeatable: a Resume runs every check again.

---

[Next · 17. Provenance and invalidation](provenance.md)
