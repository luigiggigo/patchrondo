# Testing and validation

Run these commands from the source checkout. For development setup and package
checks, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Project tests (no provider quota usage)

The [CI workflow](../.github/workflows/ci.yml) runs on pushes to `main`, pull
requests targeting `main` and manual dispatch. It tests Python 3.11 and 3.13
on `ubuntu-latest`, `windows-latest` and `macos-latest`, and checks source and
wheel packages on Linux with Python 3.13. Its jobs:

- **Collect tests**: checks documentation with `tools/check_docs.py`, compiles `src`, `tests` and `tools` and imports every test
  module with Python 3.11 and with 3.13, and checks that the shards below hold
  every test exactly once. A syntax error or a module that cannot be imported
  fails here in about a minute, before the test jobs end.
- **Python *version* / *OS* (*I/N*)**: the whole suite, run by
  `tools/run_tests.py` (below). Linux runs it in one job, macOS in two shards
  and Windows, where the suite is slowest, in four. Each shard is a job of its
  own: it fails on its own, and the others still report.
- **Check source and wheel packages**: `python -m build` and `twine check`, in
  a job of their own on Linux with Python 3.13.
- **CI result**: succeeds only when every job above succeeded. Its name does not
  depend on the number of shards, so it is the check to require if a branch
  protection is added (none was configured on October 17, 2026). It is skipped
  when the run itself is cancelled by a newer push; a job that reached its time
  limit ends as cancelled and makes it fail with that reason, never as a failed
  test.

Each job has a time limit of at most 15 minutes; new runs cancel earlier runs
of this workflow on the same branch or PR.

Only standard GitHub-hosted runners are used. GitHub documents these as
[free for public repositories](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories).
The job is skipped before runner allocation when the repository is private.
There are no artifact uploads, Actions caches, deployments or paid services.
CI uses simulated providers without account credentials or real model calls.
The publication scanner remains a local manual check because binary assets
require human review.

The full suite and package build/metadata checks belong to CI; repeating them
locally, including the Python/OS matrix, is not a routine requirement. Local
validation covers the browser, reliability, recovery protections, real-clock
and opt-in sandbox checks below, as applicable to the change, plus publication
scanning. Focused tests remain useful to diagnose failures or verify regressions.
For example, to check quota recovery while developing:

```bash
python -m unittest discover -s tests -p test_recovery.py -v
# Or without installing the package:
PYTHONPATH=src python -m unittest discover -s tests -p test_recovery.py -v
```

Dated results and platform coverage are recorded in the
[technical review](REVIEW.md).

### Durations and shards

`python -m unittest discover -s tests -v` remains the whole suite.
`tools/run_tests.py` runs the same tests, in the same order, and measures each
one from its start to its stop as unittest reports them (setUp, the test,
tearDown and cleanups); class and module fixtures are counted apart, as time
outside tests, with the time to collect the tests and the runner's own. It
prints the 20 slowest tests and the slowest modules, lists the tests that
failed, raised an error or passed unexpectedly, and in GitHub Actions adds the
same summary to the job's page. There each test ID and module name is one code
span on one line, so a backtick, a pipe or a line break in a name cannot add a
cell or a row; the JSON report and `--list` keep the IDs as unittest gives them.

```bash
PYTHONPATH=src python tools/run_tests.py -v                              # the whole suite, measured
PYTHONPATH=src python tools/run_tests.py -v --shard 2/4                  # what one CI shard runs
PYTHONPATH=src python tools/run_tests.py --shard 2/4 --list              # its tests, without running them
PYTHONPATH=src python tools/run_tests.py --report .test-tmp/durations.json   # every duration and outcome as JSON
PYTHONPATH=src python tools/run_tests.py --write-timings tools/test_timings.json
```

`--shard I/N` runs the I-th of N parts. A part holds whole test classes, so a
class keeps its fixtures and the order of its tests. The class of a test is
read from the collected test, never from its ID, whose method name may hold
dots; the JSON report records it with each test. The classes are spread by
the seconds per class in `tools/test_timings.json`, longest first, each to the
part with the least time so far: the same tests and the same file give the same
parts everywhere. A class the file does not know is estimated from the median
test, so a new test is never left out; the timings only balance the parts.
Before running, each shard checks that the N parts hold every collected test
exactly once, and a part without tests fails. The exit status is 0 only when
every test of the run passed or was skipped. Refresh the file with
`--write-timings` from a whole run on native Windows, where the suite is
slowest, when the parts drift apart.

Changing the suite can change which part holds a class, also a class the
change did not touch: a test added, removed or moved changes the classes to
spread, and the median test that estimates the classes the file does not
know. On October 18, 2026 one test added to a class the file knew moved
classes in the parts of 2 and 4 shards. The parts still hold whole classes,
each test once, in collection order, and the same tests and file still give
the same parts. Their seconds are estimates from the timings file, not
durations of a run: GitHub's runners take longer, and unevenly.

Tests use temporary Git
repositories, simulated providers, state checks and mocked CLI arguments. They
do not call Claude or Codex, validate real model output, or replace an end-to-end
test with authenticated accounts. Package checks run in CI; manual package
inspection for a versioned release is described in [PUBLISHING.md](PUBLISHING.md).
Building a repository starts several Git processes, which is slow on Windows:
most tests get a copy of one that `tests/support.py` builds with Git once per
builder and test process (`copied`, `make_repo`). A builder is the function
passed, never its name. Its Git commands run with automatic maintenance
turned off, so no Git process started in the background changes the folder
while it is copied; the copies and the tests' own Git commands keep Git's
settings. Each copy is a repository of its own, with its own `.git`; only
its first commit is the same as in other copies.

The preflight can be run in the real Codex sandbox on native Windows. It
starts the installed CLI's sandbox self-check, sends no prompt and uses no
quota:

```powershell
$env:PATCHRONDO_REAL_SANDBOX = '1'
python -m unittest discover -s tests -p test_sandbox_real.py -v
```

No automated test opens the system's folder dialog: `ServerCase` and
`tools/ui_e2e.py` set `PATCHRONDO_NATIVE_PICKER=0`, and the tests of
`tests/test_picker.py` play the dialog with Python child processes. On a
native Windows desktop the Explorer dialog itself can be opened and answered
by messages to its window (*Select Folder*, then *Cancel*); a dialog appears
for about a second each time:

```powershell
$env:PATCHRONDO_REAL_PICKER = '1'
python -m unittest discover -s tests -p test_picker.py -v
```

The macOS and Linux dialogs are checked through their commands and answers
only; they have not been opened by an automated test.

`tests/test_coherence.py` checks the acceptance record, the findings, the
workflow history and the evidence ledger together: after whole scripted runs
it rebuilds every review from its event and checks each reference both
ways. Its crash test restores the files of one run as they were just before
and just after chosen checkpoints and resumes from each. In CI it covers
eight of them; to crash before and after every checkpoint of the scenario
(46 points, about a minute on native Windows), run it alone with:

```bash
PATCHRONDO_ALL_CHECKPOINTS=1 PYTHONPATH=src python -m unittest discover -s tests -p test_coherence.py -v
```

`tests/test_verification.py` checks the verification runner with real
processes: a synthetic tool that writes JUnit XML reports, in a repository
whose path has spaces. Some of its tests check one kind of system only: the
job object that stops a check's child processes on native Windows (on POSIX
the process group does it) and a check no job object could hold, a program
without the right to run and a command ended by a signal on POSIX.
`tests/test_process.py` checks what `Result.process_tree` says on each. Run it on both to cover all of them.
On POSIX, `RefusedGroupTests` and one runner test answer the last SIGKILL of
a stopped group with EPERM, as macOS does while what is left of the group
has exited and is not yet reaped (`support.refusing`); one more test asks
the real system about a group left with a zombie, and expects macOS to
refuse and Linux to signal it. Only a macOS run checks the macOS answer.
`tests/test_agents.py` and `tests/test_verification.py` also give an agent
step and both test stages a scripted result of a timeout with and without
`kill_refused` (and one without the field): on every system, they check
the saved message, the log and the journal, and that the loop decides the
same either way. One
test runs the real pytest and is skipped where pytest is not installed, as on
CI; a skip is not a pass.

`tests/test_supervision.py` checks the supervision of an agent call's
process tree with real local processes, a grandchild that writes a
heartbeat file showing whether a tree was really stopped: normal ends,
grandchildren left running, timeouts, interruptions, stops the system does
not confirm, PIDs without identity or recycled, a live descendant that keeps
`--unlock` refused, and an unrelated process left alone. Job objects
(created before a suspended process, refused, impossible, a process that
cannot be resumed, and a run killed while its call runs, whose job the
system closes) are checked on native Windows only; process groups (a member
left behind, a run killed while its call runs, whose group goes on, a lock
whose PID was recycled) on POSIX only. Run it on both. Its `EngineTests`
run whole tasks against `support.ScriptedCLI`, real processes behind the
simulated provider. `tests/test_reconciliation.py` crashes the emulated CLI
of `tests/test_attempts.py` at each point of a call's start and end and
checks what the next Resume finds, with the system's answer about a process
tree fixed by the test.

`tests/test_provenance.py` checks the fingerprint of a task's files, the
inputs a check declares, each rule of the validity of a record, the
invalidation records and the loop with the real runner. Junctions and
reparse points are checked on native Windows; symbolic links, a name that
is not UTF-8 and a link that keeps the size and time of the file it
replaced, on POSIX. Run it on both.

`tests/test_gate.py` checks the acceptance gate: each decision and next
action from a record and a ledger built for it (stale, invalid and unknown
evidence, a newer failed run, an authorization without its operation, a
tampered ledger, the switches), the references a reviewer cites, the report,
and the real loop with scripted agents (an external check that pauses the
task once and completes it without an agent, files or a ledger that change
after the decision, crashes before and after an approval, two runs at once).

### Browser checks of the interface (no provider quota usage)

```bash
python tools/ui_e2e.py --screenshots .test-tmp/shots --output .test-tmp/ui-e2e.json
```

The check starts the real server and drives a headless Chrome or Edge on your
computer through the DevTools protocol, with the Python standard library only.
Runs it starts are real `patchrondo run` processes whose provider commands
reach a synthetic executable only; the runner refuses to start while a real
`claude` or `codex` is reachable. Fourteen scenarios compare the page with the
files on disk: the Execution Center of a real run with Adaptive Execution and
of saved states of every kind (continuations, an exhausted budget, unknown
usage, stagnation, a regression, a missing adaptive record whose Resume is
not offered, a pause on an older adaptive record, a corrupt record,
an uncertain call, calls loaded in pages), its polling through a 409, a lost
connection and a slow answer, one submission of three presses, a Resume the
backend refuses, and Settings → Execution with a configuration refused and a
bound task left unchanged; the Verification Center of a task from no gate to a gate that
waits for a person and then passes, its explorer filtered on the server and
opened from the keyboard, an export whose bundle checks as intact, a check
recorded from another session that the open page follows, and a title that
stays text; the criteria of a task from the preflight of the form to their
evidence, with approved code that waits instead of going back to the
developer, an authorization declined and then granted, a statement refused as
evidence and the task completed by the user's checks without another agent
call, the finding an issue was recorded under, and an event saved with a list
cut short; models and options chosen on the Agents page for both roles, at
the global and the project level, and a task that is then started with exactly
those arguments; a task started from the home page with one description and one
press, the test consent and a guided repair of a preparation problem; first
start and setup wizard; a run followed live with
duplicate starts refused; the activity of a scripted agent shown while it
runs, across a disconnection, a reload and a CLI without streaming; the
interface closed and reopened during a run;
reconnection after the server restarts; the recovery states; two projects with
separate settings and tasks; a 0.1 home opened in place; and layout from 1440
to 480 pixels, keyboard use, accessible names, contrast, reduced motion, a
6 MB log and a list of more than 60 tasks. Select scenarios with repeatable
`--only` options.

The check needs a local Chromium-based browser and reports a skip when none
is installed. It is separate from CI. Dated browser results and measurements
are recorded in the [technical review](REVIEW.md).

### Local reliability checks (no provider quota usage)

Run the repeatable reliability driver from a source checkout:

```bash
python tools/reliability_e2e.py --repeat 3 --output .test-tmp/reliability.json
```

It uses synthetic Claude/Codex CLIs in real subprocesses for both role pairings.
Seven scenarios cover review feedback followed by a second iteration, developer
quota, reviewer quota, Ctrl+C during review, a killed runner with a stale lock,
a task spanning three Python files with six functional tests, and automatic
resume after a reviewer usage limit. Signal and crash scenarios require POSIX
and are skipped on native Windows; use WSL2 for full coverage. Select scenarios
with repeatable `--scenario` options.

In the quota, interruption and crash scenarios the driver invokes resume after
each injected failure and checks that completed development and tests are preserved
when resuming review. After a crash it first verifies that ordinary resume
refuses the stale lock, then uses `--unlock` after the runner has exited. That
is test-driver automation. The `auto-resume` scenario instead starts a single
runner with `--auto-resume`: the synthetic reviewer reports `Retry after 300
seconds`, the runner saves its plan, waits on a virtual clock without the task
lock and retries by itself. No scenario waits for or measures a real quota.

The optional JSON report records checks, iterations, attempted provider calls,
test runs, changed files, total elapsed time and provider-call timings. Quality
evidence consists of fixture acceptance tests and validation documentation;
synthetic results do not measure model solution quality, real quota recovery or
performance on complex projects. Successful fixtures are deleted; failed
fixtures and transcripts remain outside the repository for diagnosis.

Two further checks cover automatic quota recovery, also without model calls:

```bash
python tools/recovery_checks.py protections   # any platform
python tools/recovery_checks.py real-clock    # POSIX; use WSL2 on Windows
```

`protections` removes one safeguard at a time (for example the due check under
the lock, the retry limit, the explicit-offset requirement, the refusal of a
second automatic run while a process waits, the explicit consent for tests, or
the rule that a criterion is verified only by its evidence)
from a temporary copy of the sources and expects the tests named for it to
fail. It
exits with status 1 if a removal goes unnoticed. `real-clock` lets a runner
really wait for a 12-second reset stated by a synthetic CLI, interrupts it with
Ctrl+C, restarts it and checks that the plan was kept and that the only further
call came after the planned time.

### Which tools a command offers (no model)

`tools/provider_inventory.py` starts the installed Claude Code and Codex with
the commands of each role in a throwaway repository and reads which tools they
offer. It uses no model, login or quota:

```bash
python tools/provider_inventory.py               # planted configuration only
python tools/provider_inventory.py --own-home    # also Codex with your own configuration folder
```

- The fixture plants an MCP server of the user and one of the project, and for
  Claude Code a hook of each. A control run without the restrictions must
  start them all. If it does not, the role's result is `NOT_RUN`: the absence
  of something that never starts shows nothing.
- Codex gets a model provider on this computer. It records the names of the
  offered tools and answers with an error. Every model of the CLI's catalog is
  asked, because the tools depend on the model.
- Claude Code gets a configuration folder without a login. It prints its
  `init` line and stops before any request.
- Every other connection is sent to a proxy on this computer, which refuses it
  and records the host. A host other than the CLI's own service is a failure.
- `--own-home` starts Codex with your installed plugins, only after the
  planted runs were seen to reach the local provider. Claude Code is not
  started with your login.

The exit status is 0 only when every result is `VERIFIED`, 1 after a failure
and 2 when something was `NOT_RUN`. A result covers the CLI versions and the
platform it prints. It admits no real call.

### Real provider check (uses plan quota)

> **Blocked in this source.** The following procedure describes an authorized validation campaign once [provider isolation](STATUS.md) has been established. Authorization alone cannot admit a live call. Do not treat a refusal as a pass.

`tools/provider_e2e.py` runs the loop with the real, authenticated CLIs on a
throwaway repository, once per pairing (Claude → Codex and Codex → Claude). It
verifies what simulated providers cannot: that the installed CLI versions accept
the adapter's arguments, that the developer can write inside the worktree, that
the reviewer leaves it unchanged and that both replies are extracted and parsed.

```bash
python tools/provider_e2e.py                               # versions and login only, no model calls
python tools/provider_e2e.py --authorize-provider-calls    # one developer call per pairing; the reviewer is not checked
python tools/provider_e2e.py --authorize-provider-calls --run-fixture-tests   # developer and reviewer
```

Nothing calls a model without `--authorize-provider-calls`. By default the
fixture's tests stay disabled, so each pairing ends paused at the missing test
consent after one developer call and before any review. That run checks the
developer side only: the reviewer's checks are printed as `not exercised`,
the result line counts them, and they are never reported as passed.
`--run-fixture-tests` is separate consent to run the fixture's unit
test on your machine against agent-written code; the reviewer is then called
and checked too (a parsed review, an unchanged worktree, its activity), and the
check requires a completed, approved task and may use up to four calls per
pairing. A quota,
login or interruption failure stops before the next pairing. The exit status is
0 only if no check fails; on failure the fixture and its private task
state, including provider transcripts, are kept in a temporary directory for
diagnosis. `--pairing` selects a single pairing and `--keep` preserves files
after a pass.

A pass covers only the platform, CLI versions and login reported in its output.
Record authorized runs in [docs/REVIEW.md](REVIEW.md), including their date,
platform, CLI versions and scope. Historical real-provider results are recorded
there; simulated checks do not establish compatibility with authenticated accounts.

## Documentation-only validation

Run `python tools/check_docs.py` from the repository root. It checks inline local links and heading anchors, page reachability, fenced JSON, shell examples beginning with `patchrondo`, package metadata, the runtime module inventory, project defaults and runtime environment names. It parses arguments without dispatching commands. External URLs, rendered screenshots and semantic claims require separate review.

Check Markdown destinations and anchors, cross-references, versions, milestone
claims and UTF-8/LF line endings, then run `git diff --check` and
`python tools/check_publication.py`. Review every scanner finding; a nonzero
exit is not a pass even when the findings are expected. Do not routinely
repeat the full unittest matrix or package builds for documentation edits.

Local agent instructions remain private, ignored by Git and excluded from
source distributions. Do not add public imports or generated copies of them.
The documentation describes product behavior and validation evidence without
incorporating private agent instructions.
