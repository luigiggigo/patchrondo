[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## A refused stop is said by agent steps and the earlier test stage (October 18, 2026)

This section covers changes on top of `b962214`: `process.py`
(`KILL_REFUSED`, `stop_refused`, `with_refusal`), `providers.py`, `core.py`
and `verification.py`; three new tests in `tests/test_agents.py` and
`tests/test_verification.py`; eight new mutation protections; and
ARCHITECTURE section 16, SECURITY, USAGE, TESTING, the changelog and the
publication status. The package version is unchanged, 0.2.1.

**Asked for.** Agent timeouts and the test stage before checks
(`PATCHRONDO_VERIFICATION=0`) had to keep, when `kill_refused` is true, a
warning in their logs and in the saved message, with the classification of
a timeout, the checkpoints, the decisions of the loop and the behavior
without the flag unchanged.

**Before.** Read in the code of `b962214`: `OfficialCLI._step` raised
`Timeout after Ns for provider/role` and wrote `<role>.stderr.log` from the
CLI's output alone; `core._run_tests` wrote `test-NN.log`, its journal event
and its result without any trace of the flag; and `core._test_stage` paused
any timed-out test, from either stage, with `Tests timed out; check the logs
before resuming`. The runner's own reason said it, but not the pause.

**Decisions.**

- One sentence, `process.KILL_REFUSED`, the one the runner already wrote,
  and one test, `process.stop_refused`: a timed-out result whose
  `kill_refused` is `True`. A result without the field, such as one a
  caller's own `execute` returns, is not refused.
- The sentence is added to the message of the timeout, which `_failure`
  saves as `last_error.message`, and on a last line of the log marked
  `[PatchRondo]`, after the bounded output, so that it is never cut and
  never read as the command's. The earlier stage also gives it as the text
  of its journal event and in its saved result (`message`, `kill_refused`),
  which the page and `report.md` show; an agent's attempt in the journal
  already ends with its message.
- The runner's result carries `kill_refused` in the task state when it is
  true, so the pause of a timed-out check says it too: both stages share
  that pause.
- Nothing else changes: the kind stays `timeout`, no event, checkpoint or
  decision is added or moved, the ledger records of the earlier stage keep
  their fields (their `log_sha256` covers the log as written), and without
  the flag every message, log, event and result is what it was.

**Checked against the change.** The new tests were run on native Windows
(Python 3.13.3) against the sources of `b962214`, to which only
`KILL_REFUSED` was added, with the wording `verification.py` already used,
so that the tests could import it. All three failed, each on its missing
warning: the message of an agent step (Claude and Codex), the saved pause
of a task stopped in its developer step, and the saved pause of both test
stages. Their subtests without the flag and with a result that has no such
field passed there as they pass now: what they check is the behavior of
before. Each of the eight new mutations was detected by its own failures.

Validation on October 18, 2026, with `PATH` filtered so that `shutil.which`
found neither `claude` nor `codex`, on the final sources:

| Check | Platform and result | Exit status |
|---|---|---|
| `test_agents`, `test_live_activity`, `test_workflow`, `test_recovery_checks` | Native Windows, Python 3.13.3 and 3.11.3: 68, 25, 23 and 2 tests passed | 0 |
| `test_agents`, `test_live_activity`, `test_workflow`, `test_recovery_checks` | WSL2, Python 3.12.3: 68, 25, 23 and 2 tests passed | 0 |
| `test_verification` | Native Windows, Python 3.13.3 and 3.11.3: 52 tests, 48 passed, 4 skipped (POSIX only, and real pytest) | 0 |
| `test_verification` | WSL2, Python 3.12.3: 52 tests, 50 passed, 2 skipped (job objects; real pytest) | 0 |
| `test_process` | Native Windows, Python 3.13.3 and 3.11.3: 21 tests, 15 passed, 6 skipped (POSIX process groups); WSL2: 20 passed, 1 skipped | 0 |
| Protections | WSL2, Python 3.12.3: 256 of 256 removed safeguards detected, 0 missed (8 of them new), 623 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.04 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 355 passed, 0 failed | 0 |
| Publication scanner | 129 files checked; the five findings of the section below, unchanged: three images (binary, unchanged), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |
| Python 3.11 compile of the changed sources, tests and tool | Native Windows, Python 3.11.3: 7 files | 0 |

Every provider was scripted: no model was called, and no file of either CLI
was written during the WSL2 runs. Not run: anything on macOS (the change
has nothing specific to it; CI runs it there); the whole suite, the package
build and `twine check` (CI's under the rule of October 17, 2026); the
crash test at every checkpoint (no checkpoint moved, and no findings,
history or ledger code changed); the opt-in tests in the real Codex sandbox
(the environment check did not change); the real pytest test (pytest is
not installed). The browser scenarios have no task whose stop was refused:
the page shows `last_error.message` and a test's `message` as text, as for
any other.

**Limits that remain.** The test call of a model (`OfficialCLI.verify`) and
the probes of `doctor` and of the environment check do not say it. The
ledger records of the earlier test stage have no `kill_refused` field;
their log says it. The limits of the section below remain.

**Verdict: READY for this change**, on the checks above. This is not a
release-readiness verdict.

## A timeout is not a refused start (October 18, 2026)

This section covers changes on top of `eb295cc`: `process.py`,
`verification.py`, `tests/support.py`, four new tests in
`tests/test_process.py`, two in `tests/test_verification.py`, five new
mutation protections, and SECURITY, ARCHITECTURE section 16, USAGE,
TESTING, the changelog and the publication status. The package version is
unchanged, 0.2.1.

**Observed.** CI run 39135998928 (`eb295cc`, Python 3.11, `macos-latest`
part 1 of 2, macOS 26.6.2, image `macos-26-arm64` 20261013.0424) failed
`test_verification.RunnerTests.test_a_timeout_stops_the_command_and_what_it_started`:
`('blocked', <Status.BLOCKED: 'blocked'>, 'permission_denied') != ('timeout', <Status.ERROR: 'error'>, 'timeout')`,
as run 39064594210 had on `fb6ecb1`. The log gives no traceback, since the
runner turned the exception into a result. It does give the time: the test
ended 1.1 s after the one before it, which took 0.07 s in all, and its
check has a time limit of 1 s. The program was started and stopped at its limit:
a refused start fails at once, and `test_a_start_refused_by_the_system_is_blocked`
took 0.07 s in the same job.

**Cause.** After the time limit, `process._terminate` sends TERM to the
group, waits for the leader, and ends with `os.killpg(pid, SIGKILL)`,
catching only `ProcessLookupError`. Of the calls after the limit, it is the
only one that lets an `OSError` through. What macOS answers there was read
in Apple's published sources on October 18, 2026 (not run on macOS):
`killpg` in Libc (`compat-43/FreeBSD/killpg.c`, `main` at `71bbe35`) calls
`__kill(-pgid, sig, 1)`; XNU's `killpg1` (`bsd/kern/kern_sig.c`, `main` at
`f6217f8`) answers ESRCH when no group has that ID, leaves out the members
whose state is `SZOMB`, and answers EPERM when it found none other, `posix`
being 1; a process leaves its group only when it is reaped
(`bsd/kern/kern_exit.c`, `reap_child_locked`), and the children of a
process that exits go to launchd. The check of the test starts a child
that does not ignore TERM: both die, the leader is reaped by PatchRondo,
and the child, now launchd's, is a zombie until launchd reaps it. In that
interval the last SIGKILL is answered EPERM, the `PermissionError` leaves
`process.execute`, and `verification.Runner` reads every `PermissionError`
of `execute` as a refusal to start the program. That the macOS runner
answered EPERM there was not observed: the log does not show the
exception, and no macOS was available. (Later the same day, in CI run
39149471702 of `b962214`, the test that asks the real system passed on
macOS 26.6.2 with Python 3.11 and 3.13: macOS does answer EPERM for a group
left with a zombie, as its sources say. The failed runs still show no
exception of their own.)

**Reproduced on Linux.** A scratch script replaced `os.killpg` with a model
of `killpg1` that reads the state of each member of the group from `/proc`
(ESRCH when none, EPERM when all are zombies, the real call otherwise), and
recorded the line of `process.py` of each call. WSL2, Python 3.12.3, the
sources of `eb295cc`:

| Case | Result |
|---|---|
| A member of the group is a zombie, held by a process of another group, with and without observers | `PermissionError` from `process.py:130` (`_terminate`, the last SIGKILL), 4 of 4 |
| The CI test, its orphan reaped by Linux's `init` | passed 10 of 10: the model never answered EPERM |
| The CI test, the script's process subreaper of the orphan (`PR_SET_CHILD_SUBREAPER`) and reaping it 200 ms after it died | the CI message, 5 of 5, each time EPERM at `process.py:130` |
| The same, reaping it within 2 ms | the CI message 1 of 5 (3 of 5 in an earlier run): a race |
| The same, never reaping it during the test | the CI message, 3 of 3 |

The same script with the corrected sources: the held zombie gives a
timeout without an exception, `kill_refused` false when it is reaped after
0.5 s (24 refusals, then ESRCH) and true when it is not (95 refusals in
2 s); the CI test passes 5 of 5 with the orphan reaped after 200 ms (44
refusals in all, then ESRCH) and 10 of 10 with `init`; never reaped, it is
a timeout whose reason says that what it started may still be running (3
of 3), which the CI test refuses, as it should.

**Decisions.**

- A refusal to stop is not a refusal to start, and EPERM is not taken for
  a stopped group. The last SIGKILL (`process._kill_group`) is settled
  only by the system: the signal reaching the group, or ESRCH. EPERM is
  asked again every 20 ms for `process.GROUP_SECONDS` (2 s); no other error
  of the call is caught. Every error `killpg` documents for a valid signal
  is ESRCH or EPERM.
- A group refused to the end is a timeout all the same, and says so:
  `process.Result.kill_refused`, kept in `check.kill_refused` of the record,
  and the reason of the timeout adds that the system refused to signal what
  was left of the group and that what the check started may still be
  running. A timeout stays an error that pauses at `test` with
  `verification_error`, as before: no result, pause or decision of the loop
  changes, and no agent is called.
- `_terminate` no longer raises from its `finally`, so an interruption is
  raised again instead of a `PermissionError` (which the runner would have
  recorded as a refused start, while an interruption records nothing).
- The start keeps its errors: a program not there, or one the system
  refuses to start, is still `blocked` before anything ran.
- Agent steps and the test stage before checks receive `kill_refused` and do
  not report it; before the correction they could get the `PermissionError`.
  Making them report it would change their messages, which was not asked.
  (Asked for afterwards: see
  [A refused stop is said by agent steps and the earlier test stage](#a-refused-stop-is-said-by-agent-steps-and-the-earlier-test-stage-october-18-2026).)

**Checked against the change.** The new tests were run on WSL2 (Python
3.12.3) against the sources of `eb295cc`, to which only an unused
`GROUP_SECONDS = 2.0` was added so that the tests could replace it. All six
failed. The scripted refusals raised `PermissionError` from `process.py:130`
(`_terminate`) in each of their six subtests (with and without observers,
for a refusal that ends, one that lasts and an interruption), and the child
that ignores TERM outlived its group, since the refusal was never asked
again. The runner test failed with the message of the CI runs, `('blocked',
<Status.BLOCKED: 'blocked'>, 'permission_denied') != ('timeout', <Status.ERROR:
'error'>, 'timeout')`, in both of its subtests. The real system's answer
and the program that cannot start failed only because the new field was
missing: Linux signals a zombie, so the old code raised nothing there, and
the old code already recorded a folder as `blocked`. Each of the five new
mutations was detected by its own failures.

Validation on October 18, 2026, with `PATH` filtered so that `shutil.which`
found neither `claude` nor `codex`, on the final sources:

| Check | Platform and result | Exit status |
|---|---|---|
| `test_process` | Native Windows, Python 3.13.3 and 3.11.3: 21 tests, 15 passed, 6 skipped (POSIX process groups) | 0 |
| `test_process` | WSL2, Python 3.12.3: 21 tests, 20 passed, 1 skipped (job objects) | 0 |
| `test_verification` | Native Windows, Python 3.13.3 and 3.11.3: 51 tests, 47 passed, 4 skipped (a refused last signal, a program without the right to run and a signal, POSIX only; real pytest, not installed) | 0 |
| `test_verification` | WSL2, Python 3.12.3: 51 tests, 49 passed, 2 skipped (job objects; real pytest) | 0 |
| `test_recovery_checks` | WSL2, Python 3.12.3: 2 tests passed | 0 |
| Protections | WSL2, Python 3.12.3: 248 of 248 removed safeguards detected, 0 missed (5 of them new), 557 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 355 passed, 0 failed | 0 |
| Publication scanner | 129 files checked; five findings: the three images of earlier sections (binary, unchanged), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |
| Python 3.11 parse and compile of the changed sources, tests and tool | Native Windows, Python 3.11.3: 6 files | 0 |

Every provider was scripted: no model was called, and no file of either CLI
was written during the WSL2 runs. Not run: anything on macOS, so the answer
of macOS is read from its sources and modelled, not observed; the new test
that asks the real system (`test_a_group_left_with_a_zombie_is_stopped_as_the_system_answers`)
checks it on the next macOS run of CI. Also not run: the whole suite and the
package build and `twine check` (CI's under the rule of October 17, 2026),
the crash test at every checkpoint (no checkpoint, findings, history or
ledger code changed), the opt-in tests in the real Codex sandbox (the
environment check did not change), the real pytest test (pytest is not
installed).

**Limits that remain.** A process that leaves the command's group, or a
member the user may not signal while another one could be, is not stopped
and is not reported. A zombie that macOS reaps more than `GROUP_SECONDS`
after the leader would make a timeout report what may still be running
although nothing is; whether launchd can take that long on a loaded runner
is not known. Repeating the signal while it is refused leaves the narrow
window every POSIX group signal has: if the group ended and its ID went to a
new group between two calls, that group would be signalled. Agent steps and
the test stage before checks do not report `kill_refused`.

**Verdict: READY for this correction**, on the checks above. That CI
passes on macOS is not shown by them: it needs the next run on GitHub. This
is not a release-readiness verdict. (Run 39149471702 of `b962214` then
passed in every job.)

## CI duration: review corrections (October 18, 2026)

This section covers changes on top of the CI duration change below:
`tools/run_tests.py`, `tests/support.py`, `tests/test_run_tests.py`,
`tests/test_support.py`, TESTING, the changelog and this record. No runtime
code changed: `git diff --stat fb6ecb1 -- src/` and `git status --short src/`
print nothing. The package version is unchanged, 0.2.1. A fourth correction,
of the class a shard reads for a test, was asked for on October 18, 2026
after the first three were validated; it has its own checks below.

**Findings of the review, as received.** A review of the CI duration change
on October 17, 2026 reported three defects, each with a reproduction. Before
anything was corrected, the three reproductions failed for the reasons given,
on native Windows with Python 3.11.3 and 3.13.3 (three failures, exit 1, on
each).

- P2: `support.copied` kept a built folder under the builder's
  `__module__.__qualname__`. Two builders that one factory returns have the
  same key, so the second got the first one's folder (`A, A` where `A, B` was
  asked). Confirmed. A folder is now kept under `id(build)`, and the entry
  holds the builder, so that its identity is never given to another object.
  Each builder is still built once per test process and each copy is still a
  repository of its own; the builders of the suite are distinct functions of
  their modules, so nothing they make changes.
- P3: `tools/run_tests.py` collected the tests before starting its clock,
  while its summary said the time outside tests included collection: a module
  that slept 1.2 s when imported gave `outside_tests_seconds` 0.0. Confirmed.
  The clock now starts before collection. A test is still measured from
  `startTest` to `stopTest`, and fixtures stay outside tests; an interrupted
  run still writes its partial report and leaves `--write-timings` alone.
- P3: `render` put each ID between single backticks as it was: a method
  named ``test_` | injected`` added a cell to the table. Confirmed, and the
  same held for module names, the list of tests that did not pass (a class
  fixture that failed among them) and the test named in the heading of an
  interrupted run. Each is now one code span on one line (`code`): a fence one
  backtick longer than its longest run of backticks, a space inside it when
  the name starts or ends with a backtick or a space, line breaks shown as
  `\r` and `\n`, and in a table cell every pipe escaped (GitHub splits a row
  into cells before it reads code spans, then drops the backslash). The
  summary printed in the log, the JSON report and `--list` keep the IDs as
  unittest gives them.

**Tests added.** `CopiedRepositoryTests.test_two_builders_of_one_name_keep_their_own_folders`
(two builders of one factory, each built once). `RunnerTests.test_collecting_the_tests_counts_as_time_outside_them`:
a module that sleeps 0.5 s when it is imported; wall time and time outside
tests are at least 0.45 s, time inside tests less.
`RunnerTests.test_unusual_test_ids_stay_whole_in_the_summary_and_as_they_are_in_the_report`:
the tool runs, with `GITHUB_STEP_SUMMARY`, a module whose classes and methods
are named with backticks, pipes, `\n`, `\r\n` and table rows, with a class
fixture that fails and a last test stopped from outside. Every row of both
tables has two cells; each cell, item and the heading hold one code span that
shows the ID; the report and `--list` hold the IDs unchanged. The interrupt
test also passes `--write-timings` and checks that the file is unchanged.

**Checked against the change.** Against the code before the corrections, in
a scratch copy, only the three new tests failed (native Windows, Python
3.11.3 and 3.13.3: 2 of 18 and 1 of 3, exit 1). Each safeguard was then
removed in turn from a scratch copy of the corrected code, and the tests
failed 11 times of 11 on native Windows with Python 3.11.3 and 3.13.3 and
under WSL2 with Python 3.12.3: pipes left in a cell, line breaks left, a
fence of one backtick, no space inside the fence, the interrupted ID left as
it was, pipes escaped in the list as well, module names left as they were,
the clock started after collection, timings written after an interrupt,
builders told apart by name, a builder built again for every copy.

**What the suite collects.** Through `--list` before and after the first
three corrections, with Python 3.11.3 and 3.13.3 on native Windows and 3.12.3
under WSL2 (compared with the Windows list from before): the 711 IDs
collected before are collected in the same order, with the three new ones;
the parts of 1, 2 and 4 shards hold the same tests as before, each new test
in the part of its class. Four shards hold 233, 195, 173 and 113 tests.

Validation of the first three corrections on October 18, 2026, with `PATH`
filtered so that `shutil.which` found neither `claude` nor `codex` in any run:

| Check | Platform and result | Exit status |
|---|---|---|
| The review's three reproductions, before the corrections | Native Windows, Python 3.11.3 and 3.13.3: 3 failures, for the reasons reported | 1, twice |
| The same, after | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 3 passed | 0, three times |
| `tests/test_run_tests.py` | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 18 passed | 0 |
| `tests/test_support.py` | The same three: 3 passed | 0 |
| New tests against the code before the corrections | Native Windows, Python 3.11.3 and 3.13.3: the 3 new tests failed, the others passed | 1 |
| Removed safeguards | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 11 of 11 detected | 0 |
| `compileall -q src tests tools`, then `run_tests.py --collect-only --shard-counts 1,2,4` | Native Windows, Python 3.11.3 and 3.13.3: 714 tests, none failed to import, the parts of 1, 2 and 4 shards complete; the same under WSL2, Python 3.12.3 | 0 |
| The modules that copy repositories: `test_acceptance`, `test_live_activity`, `test_recovery`, `test_verification`, `test_workflow` | Native Windows, Python 3.13.3 and 3.11.3: 64, 25, 65 (1 skipped: POSIX `tzset`), 49 (3 skipped: POSIX permissions, signals, pytest not installed) and 23 tests | 0, ten times |
| The same five modules | WSL2, Python 3.12.3: 64, 25, 65, 49 (2 skipped: job objects of native Windows, pytest not installed) and 23 tests | 0, five times |
| Protections | WSL2, Python 3.12.3: 243 of 243 removed safeguards detected, 0 missed, 480 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Publication scanner | 129 files checked; five findings: the three images of earlier sections (binary, unchanged since `fb6ecb1`), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |
| Documentation | Links and anchors of five documents resolved; changed files UTF-8 with LF and no BOM; `git diff --check` clean | 0 |

Every provider was scripted: no model was called, and no new session file
appeared under `~/.codex/sessions` on native Windows or under
`~/.claude/projects` and `~/.codex/sessions` in WSL2. Not run: the CI
workflow, so neither its durations on GitHub nor the summary as GitHub
renders it are observed (the test reads the Markdown by GitHub's documented
rules for tables and code spans); macOS; the package build and `twine check`
(CI's); the browser check, the crash test at every checkpoint and the opt-in
tests in the real Codex sandbox (no interface, checkpoint or environment
check code changed); pytest's real-pytest test, skipped on both platforms.

**The class of a test (fourth correction).** `run_tests.unit_of` took a
test's class as everything before the last dot of its ID. unittest takes any
method name, dots included, so `m.C.test_a` and `m.C.test_a.b`, two tests
of `m.C`, made two units: with two shards a class could be split between
jobs, its class fixtures run in both, while the shards still held every
test once. It was found while correcting the three findings; before the
correction the new test below failed on native Windows with Python 3.11.3
and 3.13.3 (class `A` split, `test_a.b.c` in one part and `test_a` and
`test_a.b` in the other; exit 1). `unit_of` is gone. `class_of` reads the
class from the collected test (`module.Class`, as unittest writes it in
IDs), and `partition` takes the class of every ID from a mapping built at
collection (`--shard`, `--collect-only`); IDs stay as they are. Each record
of the report holds its test's `class`, and the seconds per class
(`classes`, `--write-timings`) are added up from it. A record without one,
the skip of a class whose `setUpClass` raised `SkipTest`, no longer adds an
entry named after it: the runner of before wrote `setUpClass (test_skip` in
`classes` for such a class, checked on native Windows with Python 3.13.3.

`RunnerTests.test_a_class_stays_in_one_part_whatever_its_method_names_hold`
lists the two shards of a module whose class `A` has `test_a`, `test_a.b`
and `test_a.b.c` beside a class `B`: `A` is in one part, in collection
order, and the parts hold the five tests once each; its report records each
test's class, and `classes` names `A` and `B` only. `PartitionTests` give
`partition` the classes of their IDs, and the test of the committed timings
reads them from the collected suite. Two more safeguards were removed in
turn, the class read from the ID and the seconds of a class added up by its
ID: the tests failed on both, and all 13 removals were detected on native
Windows with Python 3.11.3 and 3.13.3 and under WSL2 with Python 3.12.3.

For this suite the class read from each test is the one the split of its ID
gave, for all 715 tests (native Windows, Python 3.13.3): with the same
collection both give the same parts. The parts of 2 and 4 shards still
changed with the new test. It is the eleventh test of `RunnerTests`, a
class the timings file knows (1.55 s); its seconds per test fell below the median,
which went from 0.1455 to 0.1385 s, and the median is the estimate of
`WorkflowTests`, the one class the file does not know. That moved the
classes of the greedy split: four shards now hold 175, 180, 225 and 135
tests, estimated at 132.97 s each (132.97 to 132.98 s before). Every test is
still in exactly one part.

Validation of the fourth correction on October 18, 2026, with `PATH` filtered
so that `shutil.which` found neither `claude` nor `codex` in any run:

| Check | Platform and result | Exit status |
|---|---|---|
| The new test, against the runner before the correction | Native Windows, Python 3.11.3 and 3.13.3: failed, class `A` split between the two parts | 1, twice |
| `tests/test_run_tests.py` | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 19 passed | 0 |
| `tests/test_support.py` and the review's three reproductions | The same three: 3 and 3 passed | 0 |
| Removed safeguards | The same three: 13 of 13 detected | 0 |
| `py_compile` of the changed files | Native Windows, Python 3.11.3 and 3.13.3 | 0 |
| `run_tests.py --collect-only --shard-counts 1,2,4` | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 715 tests, none failed to import; 2 shards hold 326 and 389 tests, 4 shards 175, 180, 225 and 135 | 0 |
| `--list` of every part of 1, 2 and 4 shards, against the lists before the four corrections | Native Windows, Python 3.11.3 and 3.13.3: the 711 IDs of before in the same order, four new ones; every count holds each test exactly once. WSL2, Python 3.12.3: the same SHA-256 of the IDs and of the four parts as on Windows | 0 |
| Publication scanner | 129 files checked; the same five findings as above | 1 |
| Documentation | Links and anchors of five documents resolved; changed files UTF-8 with LF and no BOM; `git diff --check` clean | 0 |

`tools/run_tests.py` is run by the CI workflow and `tests/test_run_tests.py`
only: protections run the test modules with `unittest` and reliability does
not use the runner, so neither was run again for the fourth correction.

**Limits that remain.** A line break in an ID is shown as `\n` in the
summary, as a name that holds a backslash and an `n` would be; the JSON
report keeps the difference. Adding a test can move every class between
shards when it moves the median per test that estimates the classes the
timings file does not know; the parts stay complete and balanced by their
estimates, and a refresh of the file with `--write-timings` removes the
estimate. The limits of the CI duration change below remain.

**Verdict: READY for these four corrections**, on the checks above. The
duration of CI on GitHub stays NOT_VERIFIED: only a run of a commit holding
these corrections can measure it. This is not a release-readiness verdict.
(Recorded before the CI run of `533ba8a` below was read.)

**The CI run of `533ba8a`.** Read with `gh run view`, its full log and the
jobs API on October 18, 2026 between 12:58 and 13:18 +02:00. Run 39114549108
tested `533ba8a`, which holds the CI duration change and the first three
corrections above, not the fourth or the fifth. Its 17 jobs completed: none
was cancelled or reached its time limit, and no step failed outside the
tests. `Collect tests` (6 s) and the package check (15 s) succeeded. The test
step failed in three jobs, each with one error and no failed assertion, in
the setup of the first test that copied a repository just built:
`test_acceptance.EngineTests.test_a_build_command_that_fails_takes_the_approval_back`
with Python 3.11 and 3.13 on `ubuntu-latest` (714 tests, 692 passed, 21
skipped), and `test_agents.EngineTests.test_a_private_folder_cannot_be_opened_to_an_agent_by_editing_the_files`
with Python 3.13 in part 1 of 2 on `macos-latest` (325 tests, 320 passed, 4
skipped). Each was `shutil.Error` from `copied`:
`<template>/.git/objects/maintenance.lock`, "No such file or directory".
`CI result` failed because the test jobs did ("tests ended with failure").
Git was 2.55.0 on Ubuntu, 2.56.0 on macOS and 2.56.0.windows.2 on Windows.

Measured by `tools/run_tests.py` in each test job of `533ba8a` (714 tests;
Windows parts of 233, 195, 173 and 113 tests), from the start of collection
to the end of the last test:

| Jobs | Measured seconds per part | Whole job |
|---|---|---|
| Python 3.11, `windows-latest` | 149.8, 193.7, 198.5, 210.7 | 2 min 51 s to 4 min 16 s |
| Python 3.13, `windows-latest` | 175.4, 199.9, 133.3, 241.5 | 2 min 32 s to 4 min 41 s |
| Python 3.11, `macos-latest` | 167.9, 204.6 | 3 min 1 s, 3 min 37 s |
| Python 3.13, `macos-latest` | 163.2 (one error), 163.9 | 2 min 55 s each |
| Python 3.11 and 3.13, `ubuntu-latest` | 136.5 and 138.3 (one error each) | 2 min 24 s, 2 min 28 s |

The timings file estimated each of the four Windows parts of that commit at
132.97 to 132.98 s, seconds of the Windows computer it was measured on. On
the runners they took 133 to 242 s, 1.0 to 1.8 times their estimate, and not
evenly: part 4 was the slowest with both Pythons. The run took 4 min 49 s,
against the 4 to 4.5 minutes estimated on October 17, 2026, and no Windows
job came near its 15-minute limit. These durations belong to `533ba8a` only.

**Nothing changes a repository while it is copied (fifth correction).** A
commit ends by starting Git's automatic maintenance: on native Windows with
Git 2.50.1, `GIT_TRACE` shows `git maintenance run --auto --quiet --detach`,
a process that goes on after the commit returned (under WSL2, Git 2.43.0
runs `git maintenance run --auto --quiet` before it returns). That such a
process held `.git/objects/maintenance.lock` while `copied` copied the
template is read from the traceback, not observed: here 150 repositories
built and copied at once, with maintenance on and with it off, gave no lock
and no failed copy on native Windows (Git 2.50.1) or under WSL2 (Git 2.43.0).
`copied` now runs a builder's Git commands with `maintenance.auto=false` and
`gc.auto=0` (`_no_background_git`), given through `GIT_CONFIG_COUNT`,
`GIT_CONFIG_KEY_<n>` and `GIT_CONFIG_VALUE_<n>` after any such settings
already in the environment, and taken away when the build ends: nothing of
them is in the template, the copies or the tests' own Git commands, which
keep Git's behaviour of before the CI duration change. With these settings,
the same trace shows no maintenance started.
`CopiedRepositoryTests.test_a_folder_is_built_without_git_maintenance_left_running_on_it`
builds with a traced commit, under a setting already in the environment: the
builder sees that setting and both of the new ones, its commit starts no
maintenance, the environment is as it was after the build, and the copy has
none of them. Before the correction it failed on native Windows with Python
3.11.3 and 3.13.3 (the build saw neither setting; exit 1). Four removals of
this safeguard (no settings, `gc.auto` only, the settings already there
replaced, the settings left in the environment) were detected, 17 of 17
removals in all.

**The shards, checked again.** On the tree with the five corrections (716
tests, 101 classes; the timings file knows all but
`test_run_tests.WorkflowTests`, estimated from the median test, 0.1385 s),
for 1 to 6 shards: every test is in exactly one part, every class in one
part, each part in collection order with each class's tests in their order,
and partitioning again with the timings and classes in reverse order gives
the same parts. `--list` of each part of 1, 2 and 4 shards gives what
`partition` gives. Native Windows with Python 3.11.3 and 3.13.3 gave the
same SHA-256 of the IDs and of the parts. Estimated seconds per part, from
the timings file (not measured):

| Shards | Tests per part | Estimated seconds per part |
|---|---|---|
| 1 | 716 | 531.88 |
| 2 | 327, 389 | 265.94, 265.94 |
| 3 | 249, 214, 253 | 177.29, 177.30, 177.29 |
| 4 | 176, 180, 225, 135 | 132.97 each |
| 5 | 101, 140, 195, 124, 156 | 106.37 to 106.38 |
| 6 | 90, 120, 159, 123, 100, 124 | 88.64 to 88.65 |

CI runs 1, 2 and 4. Against `533ba8a` the parts of 2 and 4 shards hold
other classes (4 shards: 176, 180, 225 and 135 tests instead of 233, 195,
173 and 113), because of the tests added since and of the median they moved.

Validation of the fifth correction and of the shards on October 18, 2026,
with `PATH` filtered so that `shutil.which` found neither `claude` nor
`codex` in any run:

| Check | Platform and result | Exit status |
|---|---|---|
| The new test, before the correction | Native Windows, Python 3.11.3 and 3.13.3: failed, the build saw neither setting | 1, twice |
| `GIT_TRACE` of a commit, maintenance on and off | Native Windows, Git 2.50.1: `git maintenance run --auto --quiet --detach` started, then nothing started; WSL2, Git 2.43.0: `git maintenance run --auto --quiet` started | 0 |
| 150 builds copied at once, maintenance on and off | Native Windows, Python 3.13.3, Git 2.50.1, and WSL2, Python 3.12.3, Git 2.43.0: 0 failed copies, no lock seen; the race was not reproduced | 0 |
| `py_compile` of the four changed Python files | Native Windows, Python 3.11.3 and 3.13.3 | 0 |
| `tests/test_support.py` and `tests/test_run_tests.py` | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 4 and 19 passed | 0 |
| The review's three reproductions | The same three: 3 passed | 0 |
| Removed safeguards | The same three: 17 of 17 detected | 0 |
| The modules that copy repositories: `test_acceptance`, `test_agents`, `test_live_activity`, `test_recovery`, `test_verification`, `test_workflow` | Native Windows, Python 3.13.3 and 3.11.3: 64, 66, 25, 65 (1 skipped: POSIX `tzset`), 49 (3 skipped: POSIX permissions, signals, pytest not installed) and 23 tests; WSL2, Python 3.12.3: the same counts, 49 with 2 skipped (job objects of native Windows, pytest not installed) | 0, eighteen times |
| `run_tests.py --collect-only --shard-counts 1,2,4` | Native Windows, Python 3.11.3 and 3.13.3, and WSL2, Python 3.12.3: 716 tests, none failed to import | 0 |
| The shards of 1 to 6 parts, above | The same three: each test once, whole classes, collection order, the same parts again; the same SHA-256 of IDs and parts on all three | 0 |
| Protections | WSL2, Python 3.12.3: 243 of 243 removed safeguards detected, 0 missed, 494.5 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.04 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Publication scanner | 129 files checked; the same five findings as above, none written for this change | 1 |
| Documentation | Links and anchors of nine documents resolved; changed files UTF-8 with LF and no BOM; `git diff --check` clean | 0 |

Every provider was scripted: no model was called, and no new session file
appeared under `~/.claude/projects` or `~/.codex/sessions` in WSL2 or under
`~/.codex/sessions` on native Windows. Not run: macOS, Linux outside WSL2
and Git 2.55 or 2.56, where the race was observed; the package build and
`twine check` (CI's); the browser check, the crash test at every checkpoint
and the opt-in tests in the real Codex sandbox (no interface, checkpoint or
environment check code changed); pytest's real-pytest test.

**Problems from before this change, kept apart.** The intermittent macOS
failure of `test_a_timeout_stops_the_command_and_what_it_started`, described
under CI duration below, did not occur in run 39114549108: that test passed
in all six jobs that reached it. It remains open and unchanged. Nothing else
in the run came from code older than the CI duration change.

**Limits that remain.** The fifth correction is read from the CI traceback
and from Git's trace, not from a reproduction: only a run on GitHub's
runners shows whether the copies stay whole there. Git's maintenance still
runs, as before the CI duration change, in the repositories the tests work
in; no failure has come from it. The estimates of the parts are not
durations: on GitHub the Windows parts of `533ba8a`, estimated equal, took
from 133 to 242 s.

**Verdict: READY for these five corrections**, on the checks above. The
duration and the result of CI on GitHub for a commit that holds them stay
NOT_VERIFIED until a run of that commit; the result of `533ba8a` is its own
and is not carried to another commit. This is not a release-readiness
verdict.

---

[Next · CI duration (October 17, 2026)](2026-10-ci.md)
