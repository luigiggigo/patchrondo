[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## PatchRondo 0.2: interface, projects and process truth (October 10, 2026)

Scope: local checks of the 0.2.0 working tree on one development machine,
before its source publication. Subsequent commits and CI results are recorded
below and in the current status above. No provider call was made and no plan
quota was used: every run in these checks used scripted or synthetic
providers. CLI status commands (`--version`, login status) were replaced by
fixed answers in the tests and, in the installed-package check, the provider
CLIs were removed from `PATH`.

### What changed

`patchrondo` without a command opens a local interface that works on a new
installation; a home holds several projects; settings are edited in the
interface; and the interface reports the real state of processes. The engine
(state machine, adapters, recovery policy, locks) is unchanged except for
per-task overrides, one new event and a start token in the lock file. The
changelog lists the changes; `docs/ARCHITECTURE.md` sections 7, 9 and 10 and
`docs/DESIGN.md` describe them.

Decisions that shaped the result:

- **A project is what the home was.** The engine keeps working on one
  directory; the registry maps a project to its directory. 0.1 homes are used
  in place because Git worktrees record absolute paths. Nothing is migrated,
  so nothing can be lost by a migration, and deleting `projects.json` and
  `settings.json` restores a 0.1 home exactly.
- **No framework and no build step.** About twenty ES modules and three style
  sheets served from the package. A compiled front end would have added a
  toolchain and generated files to review, and made a strict nonce-based
  policy harder to keep, for an interface of this size.
- **Status is not a process.** The page shows what the backend verified by
  process ID and start time, and "unverified" otherwise. A retry plan is shown
  as attended only while a verified process with automatic resume exists.
- **No daemon.** Recovery still needs a live `run` or `resume`. The interface
  starts those processes and reads what they persist; it has no retry logic.
- **No executable path setting.** The CLIs are still found on `PATH`; letting
  the browser name an executable would let it run one.

### Defects found by these checks and fixed

| Found by | Defect | Fix |
|---|---|---|
| Browser check, recovery scenario | The task page kept an old detail when two saves fell in the same second: its panels were refreshed by a signature built on `updated_at`, which has one-second resolution, so a paused task could keep showing "Running" below a correct header. | Panels are refreshed whenever a new detail is fetched. |
| Suite on WSL2 (`/mnt/g`) | The server cached a state file by time and size. Two saves within one timestamp tick with the same size were not seen until a later save. | The inode is part of the signature, and a file modified in the last two seconds is always read again. Regression test with a forced identical signature. |
| Suite on Python 3.11 | `tools/ui_e2e.py` had a backslash inside an f-string expression: a syntax error before Python 3.12. | Moved out of the expression; every source, test and tool parses with the 3.11 grammar. |
| Browser check | Project settings always opened as *Global*: an inner function named `route` shadowed the route argument. | Renamed. |
| Browser check | *Save changes* became active again after a successful save. | The busy state no longer restores the button's previous disabled state. |
| Browser check | Selecting the first tab raised an exception when the route had no tab part. | The route builder accepts a missing part. |
| Browser check | *Copy* in the log viewer left out text scrolled out of view. | Copies the text content of every loaded part. |
| Installed-package check | With output redirected, the link was not printed until exit (block buffering), so a script or a pipe never saw it. | The start messages are flushed; regression test with a buffered stream, which fails without the flush. |
| Unit test | An unexpected exception in a request handler closed the connection without an answer. | Answered with status 500 in the common error shape; the exception type goes to the terminal. |
| Review of the server on Windows | A second `patchrondo` could bind a port already in use, because address reuse is enabled by default and means port sharing on Windows. | Address reuse is disabled on Windows; a taken port falls back to a free one. |

### Checks, all rerun on the final code on October 10, 2026

- **Suite: 248 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3: 243
  passed, 5 skipped, exit status 0. Native Windows with Python 3.11.3: 243
  passed, 5 skipped, exit status 0. WSL2 (Linux
  6.6.87.2-microsoft-standard-WSL2, repository on `/mnt/g`) with Python 3.12.3:
  247 passed, 1 skipped, exit status 0. The skips are the four POSIX-only
  tests that existed before plus the POSIX interrupt test of the interface on
  Windows, and the native Windows refusal test on WSL2.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3: 163 checks passed, 0 failed, exit
  status 0, in eight scenarios. Timings of that run: final state on disk to
  page 0.46 s; a later change on disk to page 0.36 s; navigation to a list of
  68 tasks 48 ms; filter click to paint 15 ms; end of a 6 MB log shown in
  0.15 s; longest frame while loading earlier log output 20 ms. The same
  scenarios passed in an earlier complete run on the same day with 0.36 s for
  the first figure.
- **Protections** (`python tools/recovery_checks.py protections`), native
  Windows, Python 3.13.3: 52 of 52 removed safeguards detected, exit
  status 0. Thirteen entries are new: what the interface may claim about a
  process, what it may start, explicit consent for tests, validation before a
  configuration is written, and task overrides.
- **Real clock** (`python3 tools/recovery_checks.py real-clock`), WSL2: 10 of
  10 checks passed, the retry 0.05 s after the planned time, exit status 0.
  Skipped on native Windows.
- **Reliability driver** (`python tools/reliability_e2e.py --repeat 3`): WSL2
  42 passed, 0 failed, 0 skipped; native Windows 30 passed, 0 failed, 12
  skipped; exit status 0 on both.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both. The wheel contains the 24 files of the interface
  (`index.html`, 3 style sheets, 18 modules, 2 images) and no `AGENTS.md`.
- **Installed package.** The wheel was installed with `--no-index` in a new
  Python 3.13 environment. `patchrondo --version` printed 0.2.0; `patchrondo
  --home <new directory> --port 0 --no-browser` printed its link at once,
  served the page with a nonce policy, the scripts, style sheets and images,
  answered the snapshot with the token and 401 without it, reported both CLIs
  as not installed (none was reachable), and wrote nothing to the home.
- **Publication scanner:** exit status **1**, 91 files checked, four findings:
  `debug.log` (an ignored local log), `docs/assets/rondo-mascot-v1.png`,
  `src/patchrondo/static/rondo.webp` and `rondo-head.webp` (binary assets that
  need manual review). The same four as before this change. Not a clean scan.

One run of the suite on native Windows with Python 3.13 during development
ended with one error whose output was not kept. It was not seen again in five
later complete runs with that interpreter, six runs of the new test modules
alone, or the runs on Python 3.11 and WSL2. Its cause is not known.

### The stated acceptance criteria

| Criterion | Status | Evidence |
|---|---|---|
| `patchrondo` opens the interface with no manual initialization | Met | CLI tests; installed-package check; browser scenario *wizard* |
| A new user can configure everything from the interface | Met for project, roles, workflow, tests, recovery and retrieval. The path of a CLI executable is shown, not editable, by design | Browser scenarios *wizard*, *projects*, *recovery*; settings tests |
| Several projects can be registered and used | Met | Registry tests; browser scenario *projects* |
| Global and per-project settings work | Met | Settings tests; browser scenarios |
| Tasks can be created, started, monitored and resumed | Met with scripted providers | Browser scenarios *run*, *restart*, *recovery* |
| Information updates without reloading the page | Met; measured 0.36 to 0.46 s | Event stream test; browser scenarios *run*, *reconnect* |
| Process state is told apart from persisted state | Met on Linux (WSL2) and Windows; `ps`-based path for macOS not run | `test_runinfo`; restart and stale-lock tests with real child processes |
| Recovery Manager and retrieval are configurable from the interface | Met | Settings tests; browser scenario *recovery* |
| Rondo is in branding, onboarding and empty states | Met with the two official images | Browser screenshots; `docs/DESIGN.md` |
| Coherent, careful, responsive design | Layout checked from 1440 to 480 px in Chrome; visual quality is a judgment, reviewed from screenshots by the author of the change only | Browser scenario *quality* |
| Interactions are fluid and non-blocking | Measured in Chrome on one machine | Timings above |
| Earlier configurations and tasks stay usable | Met | 0.1 home tests with file hashes; browser scenario *legacy* |
| Existing security constraints are preserved | Met for the constraints listed in `SECURITY.md` | Protection tests for every route; static checks of the page |
| Automated tests pass | Met locally on three interpreters and two platforms | Above |
| Documentation reflects the new usage | Updated: README, architecture, design, security, contributing, publishing, changelog | This change |

### Not verified

- **Real providers.** Nothing in 0.2 was run with authenticated CLIs. Run and
  Resume from the interface start the same `patchrondo run` that the 0.1
  real-provider checks exercised, but that path was not repeated, and the
  provider status shown by the interface was only tested with fixed answers.
- **Browsers and platforms.** Chrome on native Windows only. Not Firefox,
  Safari or Edge; not Linux or macOS desktops. The server ran under WSL2 only
  in the unit tests; no browser was pointed at it there. The `ps`-based
  process check for systems without `/proc` (macOS, BSD) was not run locally,
  and CI had not run on this code at the time of writing; the follow-up below
  records its first run.
- **POSIX-only actions in a browser.** *Stop* and *Release lock and resume*
  were tested through the API under WSL2 (a real interrupt of a synthetic
  child; the `--unlock` flag reaching a mocked start), not by clicking them.
  *Release lock and resume* with the real engine was not exercised from the
  interface; the engine's own unlock rule is covered by its existing tests and
  the `crash` scenario of the reliability driver.
- **The polling fallback** of the page (used when the event stream cannot be
  kept open) and the release of the connection by a hidden tab were not
  exercised.
- **Long sessions and scale.** Pages left open for hours, hundreds of tasks,
  many projects, and logs larger than 6 MB were not tried.
- **Assistive technology.** Names, roles, focus order, contrast and reduced
  motion were checked by script. No screen reader was used.
- **Concurrent writers to the registry** from separate operating-system
  processes; the mutex was exercised with threads.

### Limits of 0.2

- Agent output is not streamed: the CLIs' output is captured and saved when a
  step ends, so the live view is the timeline of persisted events and the run
  log, not the agent's words as they are produced.
- Stop and stale-lock release are not available on native Windows.
- There is still no service that keeps a retry plan attended.
- A lock or a waiting process created by 0.1, or by a `run` on a system where
  the process check is not available, is shown as unverified.
- Rondo's states use two images, motion and a mark; dedicated illustrations
  are listed in `docs/DESIGN.md` as work to do.
- The interface is in English only.

### Follow-up: the first CI run and two test defects on macOS (October 10, 2026)

The maintainer committed and pushed the 0.2.0 tree as `c82a345`.
[GitHub CI run 38084131923](https://github.com/luigiggigo/patchrondo/actions/runs/38084131923)
(read with `gh` on October 10, 2026) failed: the four Linux and Windows jobs
passed, and both `macos-latest` jobs (Python 3.11 and 3.13) ended with 245
passed, 2 failed and 1 skipped of 248. The tests that start real child
processes passed there, so that run did exercise the `ps`-based process check.
Both failures were defects of tests added with 0.2, not of the runtime:

| Test | Cause | Fix |
|---|---|---|
| `test_a_waiting_process_blocks_a_second_automatic_run_only` | `patch("patchrondo.app.subprocess.Popen")` replaces `Popen` for the whole `subprocess` module. Without `/proc` the process check starts `ps` through it, so under the patch it received a mock and answered "unknown"; the waiting process counted as unverified and the second run was accepted (202 instead of 409). | The test hands `ps` to the real `Popen` and mocks only the start of the run. |
| `test_a_rewrite_within_the_timestamp_granularity_is_still_seen` | The background scan of the event hub reads through the same cache while the test pins the file signature. A scan between the pin and the next save stored the previous text as settled, and the test then read it back (`'Other' != 'Settled'`). The scan runs every 0.5 s; on the macOS runners the test took about 1.3 s with its setup. | The test holds the scan lock while the signature is pinned. |

The second defect needs a signature that does not follow the file, which only
the test creates: the runtime reads the signature before the file, so a scan
can pair an old signature with newer text (read again on the next scan) but
not a new signature with older text.

Both failures were reproduced under WSL2 before the fix, with the messages of
the CI log: the first with `procinfo._procfs` replaced so that the `ps` path
is taken, the second with `os.fsync` delayed by 0.2 s (three runs of three).
With the fix the same commands passed (one run, and three of three).

Checks rerun after the fix, which changed `tests/test_ui.py` only, on October
10, 2026, with scripted or synthetic providers and no provider call:

- **Suite: 248 tests.** Native Windows with Python 3.13.3 and with Python
  3.11: 243 passed, 5 skipped, exit status 0 on both. WSL2 with Python 3.12.3:
  247 passed, 1 skipped, exit status 0.
- **Protections**, native Windows, Python 3.13.3: 52 of 52 removed
  safeguards detected, exit status 0.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.04 s after the
  planned time, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 91 files checked, the same four
  findings as above (`debug.log` and the three binary assets). Not a clean
  scan.

At this local check, the fix had not been verified on macOS. Its conditions
were imitated under WSL2; subsequent CI status is recorded above. The whole
suite under the imitation of a system without `/proc` ended with 246 passed, 1 failed and 1 skipped; the
failure, `test_interface_restart_during_a_run_recovers_the_real_state`, is a
limit of the imitation, which does not reach the real child that test starts,
so parent and child disagree on the process token. That test passed in both
macOS jobs of the run above.

### Follow-up: the command line ignored the selected project in a 0.1 home (October 11, 2026)

Found by review of `Workspace.resolve`: without `--project`, a configuration
at the root of the home was returned before the registry or the selection was
read. In a home created by 0.1 and then opened in the interface, adding a
second project selects it, yet `patchrondo new` kept creating the task, its
branch and its worktree in the 0.1 repository. The existing tests covered a
0.1 home with no registry and a 0.2 home with a selection, not the two
together.

| Case, without `--project` | Before | Now |
|---|---|---|
| Root configuration, no `projects.json` | Root, no registry written | Unchanged |
| Registry with the root project only | Root | Unchanged (the only project) |
| Registry with several projects, one selected | Root | The selected project |
| Registry with several projects, none selected | Root | Error that names `--project`; `list` shows every project, labelled |
| Root project removed from the registry, one other project | Root | The registered project |
| Root project removed, no project registered | Root | Unchanged |
| Root configuration, unreadable `projects.json` | Root, registry not read | The registry error is reported |

A task ID still finds its project in every case, including a root project
that was removed from the registry (`Workspace.find_task`). The change is in
`workspace.py` and one condition of `cli.py`; the interface does not call
`resolve`. Three tests were added to `tests/test_workspace.py`, and all three
failed against the previous code before the change (the task named
"Selected" was created in the 0.1 home).

The fourth row is a deliberate change of behavior for 0.1 scripts: a home
with two projects and no selection no longer falls back to the root. A clear
error was preferred to a task created in a repository the user did not name.

The checks of this change are listed with those of the next one, which was
made on the same day: they were all rerun on the final code.

### Follow-up: a run could end on native Windows while the interface read its files (October 11, 2026)

Found by the browser check while the change above was verified. Its first run
that day ended with exit status **1**, 161 passed and 2 failed, both in the
*run* scenario: "a start while running is refused" was answered 202, and the
timeline had a second start in it. The run log of that task shows why: the
first run ended with `[WinError 5]` (access denied) when
`storage.atomic_text` replaced `state.json` after development, so no run was
active and the later start was accepted and resumed the task. The previous
`state.json` stayed in place, with status `running` and no process behind it.

Windows refuses to replace or delete a file while another process has it open
without delete sharing, which is how Python opens a file to read it. The
interface reads `state.json` of a task again whenever it changes, and
`.run.lock` when it works out what is attached to a task. Measured on native
Windows before the fix:

- One process reading the file in a loop, another saving it: 1595 of 2000
  saves failed with `PermissionError` (Python 3.13.3). Under WSL2: 0 of 2000.
- With a file open for reading in the same process, `os.replace` onto it
  failed with WinError 5 and `unlink` with WinError 32 (Python 3.13.3 and
  3.11.3). The second is what `TaskLock` does on exit, so a run could also
  leave its lock behind, on the platform where a stale lock cannot be
  released from the interface. That case was not observed in a run.

`storage.py`, `app.py` and `live.py` were not part of the change above, so
the defect came with 0.2.0, when the interface started to read these files
during a run. It may also be the unexplained error recorded above for one
Windows run on October 10; that cannot be confirmed, because its output was
not kept.

**Fix.** On Windows, `atomic_text` and the release of `TaskLock` repeat a
refused operation for up to two seconds (`SHARING_RETRY_SECONDS`), then report
the error; a refused save still leaves the previous file in place. Other
systems do not wait. Readers were already written to skip a file that is
being replaced, and were not changed. `tests/test_storage.py` has seven tests:
two hold a real file handle open and failed against the previous code on
native Windows with the two errors above; five use a stand-in for the refused
call and cover the repetition, its bound and the unchanged file on every
platform. Three entries were added to `MUTATIONS`. After the fix the
reproduction gave 0 of 2000 failed saves on native Windows with Python 3.13.3
and with 3.11.3.

**A defect of the browser check, also fixed.** A later run of
`tools/ui_e2e.py` failed one check, "the timeline lists the persisted events
in order", although that run had completed normally: the check read the
timeline as soon as the header showed *Done*, and the panels follow a detail
that is fetched after the header changes. The tool now waits up to five
seconds for the timeline to have every persisted event before reading it.
This failure appeared once in five complete runs that day and was not
reproduced on purpose; with the wait, the *run* scenario passed eight times of
eight, and the three complete runs below passed.

Checks rerun on the final code of both changes on October 11, 2026, with
scripted or synthetic providers and no provider call:

- **Suite: 258 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3 and
  with Python 3.11.3: 253 passed, 5 skipped, exit status 0 on both. WSL2 with
  Python 3.12.3: 257 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Protections**, native Windows, Python 3.13.3: 55 of 55 removed
  safeguards detected, exit status 0. The three new entries were also run
  under WSL2, where only the stand-in tests can notice them: 3 of 3 detected.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.03 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, three complete runs: 163 passed, 0
  failed, exit status 0 each time. Final state on disk to page: 0.36, 0.41 and
  0.41 s.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 92 files checked (one more: the
  new test module), the same four findings as above (`debug.log` and the
  three binary assets). Not a clean scan.

Complete runs of the browser check on October 11, in order: 161 of 163 (the
defect above, before its fix); 163 of 163; after the fix, 163, 163 and 162 of
163 (the defect of the check); after the wait was added, the three runs
listed.

Not verified:

- At this local check, neither change had been checked on macOS or in CI;
  both are now in the published source (see the current status above).
  [run 38086345062](https://github.com/luigiggigo/patchrondo/actions/runs/38086345062)
  (read with `gh` on October 11, 2026, concluded successfully) covers
  `4e9cc6c`, the commit before them.
- A reader that keeps a file open for longer than two seconds, such as a
  scanner or a backup tool: the save then fails as before, after the wait.
- The same refusal for other files a run deletes while the interface may read
  them. The attached marker is removed on a best-effort basis by design; the
  agent process files were not examined.

### Follow-up: two simultaneous requests could register one repository twice (October 11, 2026)

Found by review of `Workspace.add` and `Workspace.import_home`: both looked
for a repository or a state directory that was already registered before
taking the registry mutex, and the function that then ran under the mutex
appended its entry without looking again. A second request that made its
check before the first one saved passed it too. Each `add` also created its
own state directory, so one repository ended up as several projects with
separate tasks and worktrees.

**Fix.** The check is one function, `Workspace._refuse_registered`, called
twice: before the mutex, as before, and again as the first step under it, on
the registry that was just read. The second call does not go through
`Workspace.projects`, which can take the same mutex to register a 0.1 root
configuration; the first call has already done that. A request refused under
the mutex has created nothing, so there is nothing to roll back. Messages and
their order are unchanged. `_repositories`, which nothing else used, was
removed.

`tests/test_workspace.py` has five new tests. Four slip a competing
registration in between the check and the mutex (add and add, import and
import, and the two mixed orders through the shared repository); the fifth
registers one repository from six threads. All five failed against the
previous code on native Windows with Python 3.13.3: "ValueError not raised"
four times, and six projects for six threads. With the fix they passed 25
runs of 25 on native Windows and 25 of 25 under WSL2. Two entries were added
to `MUTATIONS`, one for each repeated check.

Separate operating-system processes, which the 0.2 section lists as not
verified, were tried with a script that is not part of the repository: six
processes started on a shared instant, each calling `Workspace.add` for the
same repository.

| Code | Platform | Rounds | Rounds with more than one entry | Per round |
|---|---|---|---|---|
| Previous (`8d79f7d`) | Native Windows, Python 3.13.3 | 5 | 5 | 6 entries, 6 state directories |
| Previous (`8d79f7d`) | WSL2, Python 3.12.3 | 5 | 5 | 6 entries, 6 state directories |
| Fixed | Native Windows, Python 3.13.3 | 10 | 0 | 1 accepted, 5 refused, 1 state directory |
| Fixed | WSL2, Python 3.12.3 | 10 | 0 | 1 accepted, 5 refused, 1 state directory |

Checks rerun on the final code on October 11, 2026, with scripted or
synthetic providers and no provider call:

- **Suite: 263 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3 and
  with Python 3.11.3: 258 passed, 5 skipped, exit status 0 on both. WSL2 with
  Python 3.12.3: 262 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Protections**, native Windows, Python 3.13.3: 57 of 57 removed
  safeguards detected, exit status 0.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.03 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, one run: 163 passed, 0 failed, exit
  status 0. `workspace.py` is not one of the interface modules; the check was
  run because it registers one repository twice through the interface.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 92 files checked, the same four
  findings as above (`debug.log` and the three binary assets). Not a clean
  scan.

Not verified:

- At this local check, the change had not been checked on macOS or in CI;
  it is now in the published source (see the current status above).
  [run 38132089056](https://github.com/luigiggigo/patchrondo/actions/runs/38132089056)
  (read with `gh` on October 11, 2026, all six jobs successful) covers
  `8d79f7d`, the commit before it.
- Simultaneous requests through the HTTP interface. The interface calls the
  same two functions, and the tests call them directly.
- Two registrations of one repository under different paths that
  `Path.resolve` does not make equal, such as a second mount of the same
  folder. The comparison is by resolved path, as before.

### Follow-up: a process that could not be verified was treated as gone (October 11, 2026)

Found by review of `runinfo.runtime` and `App.remove_project`. A recorded
process whose existence the host cannot confirm (no start token, access
denied, a failed probe) was correctly not shown as running or waiting, but two
actions then went on as if it were gone:

- With a `scheduled` plan and such a process (`plan_unverified`),
  `waiting_process` was false, so a second run with automatic recovery was
  accepted beside a process that might still be waiting for the same plan.
- `remove_project` refused only `active` tasks. A project could be removed
  from the registry while a recovery process that could not be verified was
  still recorded for one of its tasks, and would then retry out of sight.

The engine was not at risk: the task lock and the check of the saved plan
under it still decide every provider call. The defect was in what the
interface allowed.

**Fix.** `runtime` now returns `unverified`, the process IDs of the recorded
processes it cannot verify, and `waiting_unverified` for `plan_unverified`.
`active` and `waiting_process` are unchanged, so nothing unverified is shown
as running, waiting or attended. `start_run` refuses a run with automatic
recovery when `waiting_unverified` is set, on the same condition as for a
verified waiting process; a run with `auto_resume: false` stays possible.
`remove_project` refuses while any task has an entry in `unverified`. Both
refusals are status 409 and name the process ID and the marker file. A marker
is still deleted only when its process is verified gone; nothing new removes
one. The task page shows *Run now* with the recovery switch off, and a note
with the file to delete once a person has checked, as it already does for a
stale lock on native Windows.

`tests/test_runinfo.py` has two new tests and one extended; `tests/test_ui.py`
has one new test for the run and one for the removal. Against the previous
code on native Windows with Python 3.13.3 the removal test received 200 and
the project was gone; the other new tests stopped at the missing fields.
Three entries were added to `MUTATIONS`, one for each refusal and one for the
field; each removal is detected (below), which is the evidence that the run
test fails without its refusal. `tools/ui_e2e.py` has six new checks in the
*recovery* scenario.

Checks rerun on the final code on October 11, 2026, with scripted or
synthetic providers and no provider call:

- **Suite: 267 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3 and
  with Python 3.11.3: 262 passed, 5 skipped, exit status 0 on both. WSL2 with
  Python 3.12.3: 266 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Protections**, native Windows, Python 3.13.3: 60 of 60 removed
  safeguards detected, exit status 0.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.04 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, one run: 169 passed, 0 failed, exit
  status 0.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 92 files checked, the same four
  findings as above (`debug.log` and the three binary assets). Not a clean
  scan.

Not verified:

- At this local check, the change had not been checked on macOS or in CI;
  it is now in the published source (see the current status above).
  [run 38134941472](https://github.com/luigiggigo/patchrondo/actions/runs/38134941472)
  (read with `gh` on October 11, 2026, completed successfully) covers
  `115d151`, the commit before it.
- A process that is unverifiable for a real reason. Every test uses a marker
  without a start token for a live process ID. Access denied by the operating
  system and a failing `ps` were not produced.
- The run dialog for this state in a browser. The browser check confirms the
  label, the note, the *Run now* button and both refusals through the API; it
  does not open the dialog.

Limits that remain:

- A marker that can never be verified (a process ID reused by a program this
  user may not inspect) keeps both refusals until a person deletes the file.
  There is no button for it: the interface does not delete a marker on a
  person's word alone.
- An unverifiable process recorded for a task with no retry plan does not
  refuse a start; the task lock decides, as before. It does refuse the removal
  of the project.
- A home used from both native Windows and WSL2 was not examined. Process IDs
  of one are checked against the process table of the other, so a marker
  written by one side can be judged gone by the other.

### Follow-up: a page could connect to a hub whose scan had just stopped (October 11, 2026)

Found by review of `live.Hub._loop`. With no listener and no request for
fifteen seconds the scanning thread ends. It made that decision in one section
under the hub's lock and cleared `Hub.thread` in a second one. A `subscribe`
that ran between the two was counted too late to keep the thread, and still
found `Hub.thread` set, so it started no other. The thread then ended. The
stream of that page stayed open and received heartbeats, so the page neither
reconnected nor marked itself as disconnected, and showed no change until
something asked for a snapshot, which scans and starts the thread again.

**Fix.** The decision and the withdrawal are one section. A listener is either
counted before the thread decides, and the thread goes on, or arrives after
the thread has withdrawn, and `_ensure_running` starts a new one. Nothing else
in the hub changed.

`tests/test_ui.py` has a new class, `LiveIdleTests`, with two tests on a hub
over a stub application. The first subscribes at the exact point of the
defect, from the scanning thread as it leaves the section in which it found
the hub idle, and then expects a live thread and events without a snapshot
request. Against the previous `live.py` (`45259fd`) on native Windows with
Python 3.13.3 it failed with "a listener was left without a scanning thread".
The second covers the ordinary case, which had no test: the thread ends when
nobody listens and the next listener starts one. One entry was added to
`MUTATIONS`; it restores the two separate sections.

Checks rerun on the final code on October 11, 2026, with scripted or
synthetic providers and no provider call:

- **Suite: 269 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3 and
  with Python 3.11.3: 264 passed, 5 skipped, exit status 0 on both. WSL2 with
  Python 3.12.3: 268 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Protections**, native Windows, Python 3.13.3: 61 of 61 removed
  safeguards detected, exit status 0.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.04 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, one run: 169 passed, 0 failed, exit
  status 0.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 92 files checked, the same four
  findings as above (`debug.log` and the three binary assets). Not a clean
  scan.

Not verified:

- The defect in a running server. It needs a subscription in the instant
  between two acquisitions of one lock, after fifteen idle seconds. The page
  asks for a snapshot just before each stream, which renews the time of last
  use, so with the page the thread would also have to be suspended between
  the two sections for that whole exchange. It was produced only by placing
  the subscription there in a test, and was not observed in use.
- At this local check, the change had not been checked on macOS or in CI;
  it is now in the published source (see the current status above).
  [run 38137546425](https://github.com/luigiggigo/patchrondo/actions/runs/38137546425)
  (read with `gh` on October 11, 2026, completed successfully) covers
  `45259fd`, the commit before it.
- The page's side of it in a browser. The browser check opens streams while
  the scan is running and does not wait for it to stop.

### Follow-up: a late answer could be drawn into another log file (October 11, 2026)

Found by review of `logsPanel` in `static/js/views/task.js`. "Load earlier
output" sent a request and, when the answer came, inserted its text into the
view and took its offset as the start of what was shown. It did not check
which file the view showed by then. If another file was chosen while the
request was unanswered, the view of that file received text of the previous
one, and the size line and the "Load earlier output" button described the
wrong file.

The new check for this showed a second defect of the same kind. While the
request that opens a file was unanswered, the viewer's position in that file
was zero. A change to the task noticed in that time started the request for
new output from that position: the whole file was read from its first byte in
200 kB slices and drawn. In the check this drew 6,020,090 characters of a
6 MB log whose last 200 kB should have been shown.

**Fix.** Each opening of a file has a number. Opening, earlier output and new
output share one request at a time, and an answer is used only if its number
is still the current one; an error of a superseded request is not shown
either. A file that grew while its end was being read is brought up to date
when the opening completes. The comparison by file identifier that the
opening and the new output used before is replaced by the number, because it
could not tell a file from the same file opened again.

`tools/ui_e2e.py` has eight new checks in the `quality` scenario. They hold
back one answer in the page, choose another file or change the log on disk,
and then release it. Against the previous `task.js` (`ee34619`) on native
Windows two of them failed: "a late answer for the previous file is not drawn
into the file now shown" and "nothing else is read into the view while a log
is still opening". No entry was added to `MUTATIONS`: the unit tests do not
run the page, so they cannot notice this safeguard being removed.

Checks rerun on the final code on October 11, 2026, with scripted or
synthetic providers and no provider call:

- **Suite: 269 tests.** Native Windows 11 (10.0.26200) with Python 3.13.3 and
  with Python 3.11.3: 264 passed, 5 skipped, exit status 0 on both. WSL2 with
  Python 3.12.3: 268 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both.
- **Protections**, native Windows, Python 3.13.3: 61 of 61 removed
  safeguards detected, exit status 0.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.03 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, one run: 177 passed, 0 failed, exit
  status 0.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 92 files checked, the same four
  findings as above (`debug.log` and the three binary assets). Not a clean
  scan.

Not verified, and one defect left as it was:

- When the request that opens a file fails, the view shows the error and the
  next change to the task reads the file from its first byte, as before this
  change. For a small file that is a retry; for a large one it loads all of
  it. Seen by reading the code, not reproduced, and not changed here.
- The change in Edge. At this local check it had not been checked on macOS
  or in CI; it is now in the published source (see the current status above).
  [run 38143812643](https://github.com/luigiggigo/patchrondo/actions/runs/38143812643)
  (read with `gh` on October 11, 2026, completed successfully) covers
  `ee34619`, the commit before it, and CI does not run the browser check.
- The defect with a slow answer from a real server. Requests to the local
  server are answered in milliseconds, so both defects were produced only by
  holding an answer back in the page.

### Addition: live activity of the agents (October 11, 2026)

Until this change a step was visible when it ended: the adapter waited for the
CLI and saved its output. The task page now shows what the agent's CLI reports
while it works. `docs/ARCHITECTURE.md` section 11 describes the design; this
entry records the decisions that were not obvious, what was checked and what
was not.

**Decisions.**

- *Where the outcome comes from.* Unchanged: Claude's final `result` object,
  or the file Codex writes with `--output-last-message`, then `parse_review`
  and the test gate. The stream is recorded and never read back. A stream with
  events and no result is an `empty_output` failure. A reviewer's message that
  contains a verdict word is recorded as withheld, so the page cannot show
  "APPROVED" before the engine has validated anything.
- *`--include-partial-messages` is not used.* It gives text word by word, and
  with it one line per token, including thinking deltas. Complete messages and
  tool calls arrive as each is finished, which is what the view shows.
- *No probe of the CLI.* Asking a CLI for its help before each step would have
  been a second place that starts a provider CLI: the unit tests would have
  started the real `claude` installed on this computer, and the synthetic
  runners would have counted the probe as a provider call. Instead the step is
  started with the streaming options, and a CLI that exits at its own
  arguments naming one of them, before printing an event, is started once more
  with the previous arguments. Both CLIs validate arguments before opening a
  session, so the refused start reaches no model. `PATCHRONDO_LIVE_ACTIVITY=0`
  selects the previous arguments from the start.
- *One journal file per task, attempts as a field.* The cursor is then one byte
  offset, valid across reconnections and server restarts. Appending under the
  task lock keeps a single writer.
- *What is not recorded.* Internal reasoning, in the journal and in the step's
  transcript. The text a successful Claude tool returned (file content more
  often than not): its size only. Activity is not put into the snapshot.

**Evidence for the formats.** The options were read on October 11, 2026 from
`claude --help` of Claude Code 2.1.295 (native Windows) and 2.1.291 (WSL2) and
from `codex exec --help` of codex-cli 0.160.1 (WSL2); these commands make no
model call. The Claude line types are those of
https://code.claude.com/docs/en/headless, read the same day. The Codex event
and item types are those of `codex-rs/exec/src/exec_events.rs` at
`rust-v0.160.1`. No real provider call was made: the user had not authorized
one.

**Defects found by the checks while this was written, and fixed.**

| Found by | Defect | Fix |
|---|---|---|
| The existing suite (111 errors on the first run) | `Journal.emit` named its first parameter `kind`, and the end of a failed attempt passed a field of the same name: every failing step raised `TypeError` from the code that must never raise, and left the journal file open. | The event type is positional-only, and the attempt records its end and closes the journal in a `finally`. |
| A new journal test | An event longer than a journal line was reduced to its identity at once. | Collections are dropped first; the text only if the line is still too long. |
| The publication scanner | A made-up key block in the redaction test was reported as a possible private key. | The test puts the marker together from two parts; the scanner is back to its four earlier findings. |
| Screenshots of the new scenario | The mascot in the header of the view was drawn at the natural size of the image, and expandable blocks showed two disclosure marks. | Styles corrected. |
| Runs of the new scenario | Two of its checks compared a count taken before an event with one taken after it. | The counts are taken once the page is known to be disconnected; the list is read with `textContent`, because rows scrolled out of view are skipped by layout. |

**Checks, all rerun on the final code on October 11, 2026**, with scripted or
synthetic providers and no provider call:

- **Suite: 344 tests** (269 before; new: `test_activity`, `test_live_activity`,
  eleven process tests, seven HTTP tests, one test of the provider check).
  Native Windows 11 (10.0.26200) with Python 3.13.3 and with Python 3.11.3:
  338 passed, 6 skipped, exit status 0 on both. WSL2 (kernel 6.6.87.2) with
  Python 3.12.3: 343 passed, 1 skipped, exit status 0.
- **Reliability driver** (`--repeat 3`): WSL2 42 passed, 0 failed, 0 skipped;
  native Windows 30 passed, 0 failed, 12 skipped; exit status 0 on both. Its
  synthetic CLIs ignore the streaming options and print one result, so these
  runs also exercise a CLI that streams nothing.
- **Protections**, native Windows, Python 3.13.3: 69 of 69 removed safeguards
  detected, exit status 0. Eight are new: a reviewer's progress recorded as a
  verdict; Codex reasoning and Claude thinking kept in the transcript; the
  stream taken as the answer when the final result is missing; a step started
  again after the CLI had begun to work; a journal that cannot be written
  failing the step; a failing observer disturbing its process; a cursor inside
  a line accepted.
- **Real clock**, WSL2: 10 of 10 checks passed, the retry 0.04 s after the
  planned time, exit status 0.
- **Browser check** (`python tools/ui_e2e.py`), native Windows, Chrome
  154.0.8037.99 headless, Python 3.13.3, one run of the nine scenarios:
  234 passed, 0 failed, exit status 0. The new `live` scenario has 56
  checks. In that run a message printed by the scripted CLI reached the page
  in at most 0.21 s (0.205 s measured), on one machine and a local server.
- **Packages.** `python -m build` into a directory outside the repository
  produced `patchrondo-0.2.0.tar.gz` and `patchrondo-0.2.0-py3-none-any.whl`;
  `twine check` passed both.
- **Publication scanner:** exit status **1**, 98 files checked,
  the same four findings as above (`debug.log` and the three binary assets). Not a clean scan.

**The stated acceptance criteria.**

| Criterion | Evidence | Result |
|---|---|---|
| Activity is visible while the process is still running | `test_activity_is_visible_while_the_agent_process_is_still_running` holds a scripted CLI alive and reads its messages from the journal while its PID file exists and the state says `running`; `test_output_is_seen_before_the_process_ends` does the same one level down; the browser scenario reads the first row while the developer process runs | Met with scripted CLIs |
| Events appear within about a second | Process: under 1 s from the child's own timestamp. HTTP stream: under 1 s per event. Page: at most 0.21 s in the run above | Met on this machine |
| The task completes exactly as before | `test_the_task_ends_exactly_as_without_live_activity` compares state, history, tests, handoff, report and saved files with and without live activity; the recovery plan is the same in `test_quota_recovery_plans_the_same_retry_with_live_activity` | Met with scripted CLIs |
| After a restart earlier events are there and new ones arrive once | `test_a_client_that_reconnects_misses_nothing_and_sees_nothing_twice` (two connections, then another server on the same journal); the browser scenario stops the server during a run, restarts it, and later reloads the page | Met |
| A CLI without streaming is reported and a safe fallback is used | `test_a_cli_that_refuses_the_streaming_options_runs_as_before_and_says_so`, `test_a_cli_without_streaming_runs_and_the_journal_says_why`, the last part of the browser scenario | Met for a CLI that refuses the options |
| A reviewer is not APPROVED before final validation | `test_a_reviewer_is_not_approved_before_its_answer_is_validated`, `test_a_reviewer_without_a_final_answer_is_not_approved`, the reviewer part of the browser scenario | Met |

**Not verified.**

- **The real CLIs.** Everything above ran against scripted processes that
  print what the documentation and the source say the CLIs print. Not
  confirmed by a real run: that Claude Code's `result` line carries
  `structured_output` when `--json-schema` is combined with `stream-json` (the
  documentation shows it for `--output-format json`); that Codex in `--json`
  mode reports a usage limit as `error` and `turn.failed` events with the
  wording and exit status the classification expects; how much either CLI
  buffers; how `claude.exe` on native Windows behaves writing to a pipe
  instead of a file. `tools/provider_e2e.py --authorize-provider-calls` now
  fails when a CLI reports no activity, and is the way to check this; until
  then `PATCHRONDO_LIVE_ACTIVITY=0` restores the previous command lines.
- **Releasing the connection of a hidden tab** (after thirty seconds) and
  **the fallback to asking for pages** when a stream cannot be kept open: both
  are in `js/live.js` and neither was exercised in a browser.
- **Other browsers and systems.** Chrome on native Windows only. WSL2 has no
  browser. Not Edge, Firefox, Safari, Linux or macOS.
- **CI.** The change is published in `c9f6e1e`; the current status above
  records its CI run. CI does not run the browser check.

**Limits of this addition.**

- Claude Code's text appears per complete message, not per word.
- `redact` recognizes common shapes of credentials and nothing else. The
  journal holds command lines, file paths and the end of command output:
  private project data.
- One attempt records at most 5000 events; the journal of a task is not
  rotated or trimmed across attempts.
- With a stream, `<role>.stdout.log` is the transcript without reasoning,
  limited to its first and last lines; the complete raw output of the CLI is
  not kept anywhere.
- On native Windows a timeout still ends only the direct child. If a
  descendant keeps the output pipe open, reading stops two seconds after the
  exit and the reader thread stays blocked until that descendant ends.

## Remaining limitations

The remaining limitations are explicit:

1. Real Claude/Codex accounts were checked in two local runs on one platform and one pair of CLI versions, including passing fixture tests and approval in both pairings (see the runs above). The fixture is trivial; larger projects and reviewer-feedback iterations remain unvalidated with real accounts. The initial review environment did not have Claude installed. `doctor` checks availability/login and does not guarantee flag compatibility for every release; `tools/provider_e2e.py` does not cover resumption after an interruption.
2. Target-project tests execute on the host. Codex can run commands allowed by its sandbox and load personal configuration. Untrusted code requires a dedicated environment.
3. Capture bounds RAM use but not disk space until timeout. Use disk quotas in isolated runners.
4. Native Windows terminates only direct children; private ACLs and stale-lock recovery do not have POSIX guarantees. WSL2 remains recommended.
5. Fingerprints exclude ignored files, submodule contents and external dependencies/services. They do not eliminate every concurrent-edit race. Avoid other writers during a task and do not run multiple `--unlock` operations simultaneously.
6. There was no original Git history to inspect. The review covers the supplied source, not other copies or external repositories.
7. The 0.2 interface was checked in one browser on one platform with scripted providers; see the section above for what was not verified. It is a single-user local tool: whoever holds its session token can start runs with the user's accounts.
8. Automatic quota recovery is opt-in and needs its foreground process to stay alive; there is no service that resumes a saved plan. Usage limits are recognized from CLI text and may be misclassified, with the retry limit as the bound. Reset times are used only in explicit forms, validated with simulated output. Locks are not recovered automatically, and native Windows cannot check recorded PIDs.
9. Live activity was checked with scripted CLIs only. The streaming options were read from the help of the installed CLIs and the event formats from documentation and source; no authorized real run has confirmed them, including structured output of a Claude reviewer in a stream and the form of Codex's usage-limit errors in `--json` mode. The journal masks only common shapes of credentials and is not trimmed across attempts.

Source publication does not establish production readiness or authenticated-CLI
compatibility. [PUBLISHING.md](../../PUBLISHING.md) describes validation and publication
of future updates and versioned releases.
