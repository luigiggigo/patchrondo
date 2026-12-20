[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## Tests written by the developer at the test consent (November 7, 2026)

This section covers a working tree on top of `92e5103` (the first commit
from the Add project form): `core.draft_tests` and its helpers,
`core._callers` (the environment manager, `live` and the adapter of a run,
taken out of `run_task` so that one place holds what the existing
protections check for both), `--draft-tests` in `cli.py`, `draft_tests` and
`confirm` in `App.start_run`, the consent card in
`static/js/views/task.js`, three event sentences in `static/js/tasks.js`,
two rules of `views.css`; `tests/test_draft_tests.py` (10 tests); the
`start` scenario and the synthetic CLI of `tools/ui_e2e.py`; six mutation
protections; USAGE, ARCHITECTURE, SECURITY and the changelog. The user chose
the developer writing tests and commands, and the task's developer as the
agent.

**Decisions.** It is not a step of the loop, so the loop's events and
decisions do not change (`DECIDED` and the coherence scenario hold). It runs
as a run does (process, lock, environment check, frozen step settings), so
the page follows it and the reviewer later checks the tests with the code.
The files it changed are read from the worktree by content hash, not taken
from its answer. Its commands only fill the field: the browser check found
that a proposed `python -m unittest` leaves `__pycache__` in the copy, which
the runner rightly refuses, so the prompt asks for commands that leave no
file Git does not ignore.

**Checks run** (November 7–8, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Chrome 156.0.8078.80 headless; WSL2 Ubuntu 24.04, Python
3.12.3; scripted or synthetic providers only, no real provider call):

| Check | Platform | Result |
|---|---|---|
| `py_compile` of every changed Python file | Windows, 3.11.3 | exit 0 |
| `test_draft_tests`, `test_environment`, `test_history`, `test_recovery_checks` after `_callers` | Windows, 3.13.3 and 3.11.3 | 10, 42, 16, 2 tests, all OK |
| `test_firstcommit`, `test_ui`, `test_frontend`, `test_browser_tools`, `test_findings`, `test_acceptance`, `test_cli` | Windows, 3.13.3 and 3.11.3 | 12, 62 (1 skipped), 6, 5, 28, 69, 2 tests, all OK (before `_callers`) |
| `tests/test_coherence.py` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Windows, 3.13.3 | 9 tests, OK, 141 s |
| `tools/run_tests.py --collect-only --shard-counts 1,2,4` | Windows, 3.13.3 | 921 tests, no module failed to import |
| `tools/run_tests.py` (the whole suite) | WSL2, 3.12.3 | 921 tests, OK, 23 skipped, exit 0 |
| The six new protections alone, and the same tests without a mutation | Windows, 3.13.3 | 6 of 6 detected; unchanged copy passes |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 359 of 359 removed protections detected, exit 0 |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 / Windows, 3.13.3 | 42 passed / 30 passed, 12 skipped (POSIX signals), exit 0 both |
| `tools/ui_e2e.py`, all 13 scenarios, nothing else running | Windows, 3.13.3 | 408 of 408 checks, exit 0, 153 s |
| `tools/check_publication.py` | Windows, 3.13.3 | exit 1, the same 6 findings as before |
| `git diff --check`; CRLF in changed or new files | Windows | exit 0; none |

**Not run, and why.** No real Claude Code or Codex was asked to write tests:
that uses quota and needs the user's authorization. Whether real CLIs end
their answer with the JSON object the prompt asks for is therefore not
confirmed; an answer without it keeps the files written and proposes no
command.

## A first commit from the Add project form (November 7, 2026)

This section covers a working tree on top of `d65c39b`: the new module
`firstcommit.py`, `app.first_commit_plan`, `app.first_commit` and
`first_commit` in `inspect_repository`, two routes in `ui.py`,
`firstCommitPanel` and `repositoryField` in `static/js/views/projects.js`
and rules of `views.css`; `tests/test_firstcommit.py` (12 tests), the routes
in the token test of `tests/test_ui.py`; `scenario_first_commit` in
`tools/ui_e2e.py`; six mutation protections; USAGE, ARCHITECTURE, SECURITY
and the changelog.

**Decisions.** The files are listed before anything is written, through a
temporary bare repository used with `--work-tree` outside the folder, so
`.gitignore` and the global excludes apply as `git add` would apply them.
The commit adds exactly the reviewed list (`--literal-pathspecs`, names on
standard input, so `[ab].txt` stays a name), and a digest of that list
refuses a folder that changed. The computer this was built on has no global
`user.name` or `user.email`, and `git var GIT_AUTHOR_IDENT` failed there as
`git commit` did ("unable to auto-detect email address"): the page asks for
them and passes them with `git -c` for the one commit, rather than writing a
configuration file. The user's hooks and signing apply; a refused commit
leaves the new repository in place and offers the commit again.

**Checks run** (November 7, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Git 2.50.1, Chrome 156.0.8078.80 headless; WSL2 Ubuntu
24.04, Python 3.12.3, Git 2.43.0; scripted or synthetic providers only, no
real provider call):

| Check | Platform | Result |
|---|---|---|
| `py_compile` of every changed Python file | Windows, 3.11.3 | exit 0 |
| `test_firstcommit`, `test_ui`, `test_picker`, `test_frontend`, `test_browser_tools`, `test_recovery_checks`, `test_run_tests` | Windows, 3.13.3 and 3.11.3 | 12, 62 (1 skipped), 19 (3 skipped), 6, 5, 2, 19 tests, all OK |
| `tests/test_firstcommit.py` | WSL2, 3.12.3 | 12 tests, OK |
| `tools/run_tests.py --collect-only --shard-counts 1,2,4` | Windows, 3.13.3 and 3.11.3 | 911 tests, no module failed to import |
| `tools/run_tests.py` (the whole suite) | WSL2, 3.12.3 | 911 tests, OK, 23 skipped, exit 0 |
| The six new protections alone, and the same tests without a mutation | Windows, 3.13.3 | 6 of 6 detected; unchanged copy passes |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 353 of 353 removed protections detected, exit 0 |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 / Windows, 3.13.3 | 42 passed / 30 passed, 12 skipped (POSIX signals), exit 0 both |
| `tools/ui_e2e.py`, all 13 scenarios, nothing else running | Windows, 3.13.3 | 403 of 403 checks, exit 0, 152 s |
| `tools/check_publication.py` | Windows, 3.13.3 | exit 1, the same 6 findings as before (`.claude/`, `debug.log`, four images) |
| `git diff --check`; CRLF count of every changed or new file | Windows | exit 0; 0 in each |

**Not run, and why.** No commit was made in a real folder of the user's:
every check used temporary folders with Git settings of their own. Signing
with a real key and a hook that asks for input were not tried; a command
that does not end stops after 60 s with "Git did not answer in time". On
macOS the module was not run; its Git calls are the same as on Linux.

## The system's folder dialog for Browse (November 7, 2026)

This section covers a working tree on top of `b429da0`: the new module
`picker.py`, `app.pick_folder` and `App.picker`, the `/api/fs/pick` route and
the dialog closed by `DashboardServer.close_runs` in `ui.py`,
`repositoryField` in `static/js/views/projects.js` and one rule of
`views.css`; `tests/test_picker.py` (19 tests), the route in the token test of
`tests/test_ui.py`, `PATCHRONDO_NATIVE_PICKER=0` in `ServerCase`; the
`projects` scenario of `tools/ui_e2e.py` and the switch for every scenario;
seven mutation protections; USAGE, ARCHITECTURE, TESTING, SECURITY and the
changelog.

**Decisions.** The browser's own dialog never gives a page a local path,
so the dashboard opens the system's dialog. On Windows it is the Explorer
dialog through `ctypes` in a child process, not PowerShell's
`FolderBrowserDialog` (the older tree), and not `tkinter`, which is not
always installed. An invisible topmost owner keeps the dialog above the
browser; Windows may still keep the focus where it was, so the page says
the dialog may be behind it. Requests wait at most 20 s each: some browsers
drop a request after about five minutes.

**Checks run** (November 7, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Chrome 156.0.8078.80 headless; WSL2 Ubuntu 24.04, Python
3.12.3; scripted or synthetic providers only, no real provider call):

| Check | Platform | Result |
|---|---|---|
| `py_compile` of every changed Python file | Windows, 3.11.3 and 3.13.3 | exit 0 |
| `tests/test_picker.py` with `PATCHRONDO_REAL_PICKER=1`: the Explorer dialog opened in a folder with a space and `è`, answered by messages to its window | Windows, 3.13.3 and 3.11.3 | 19 tests, 18 passed, 1 skipped (the POSIX entry point), exit 0 each; the dialog had its title, was topmost, *Select Folder* gave that folder and *Cancel* `cancelled` |
| `test_picker`, `test_ui`, `test_frontend`, `test_browser_tools`, `test_recovery_checks`, `test_run_tests` | Windows, 3.13.3 and 3.11.3 | 19 (3 skipped), 62 (1 skipped), 6, 5, 2, 19 tests, all OK |
| `tools/run_tests.py --collect-only --shard-counts 1,2,4` | Windows, 3.11.3 and 3.13.3 | 899 tests, no module failed to import |
| `tools/run_tests.py` (the whole suite) | WSL2, 3.12.3 | 899 tests, 876 passed, 23 skipped, exit 0 |
| `picker.Picker().open("/tmp")` | WSL2 (WSLg, neither `zenity` nor `kdialog`) | `unavailable`: "Neither zenity nor kdialog is installed" |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 347 of 347 removed protections detected, exit 0 |
| The seven new protections alone | Windows, 3.13.3 | 7 of 7 detected; the switch's protection lists only tests with their own environment, since a route test would open the real dialog |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 / Windows, 3.13.3 | 42 passed / 30 passed, 12 skipped (POSIX signals), exit 0 both |
| `tools/ui_e2e.py`, all 13 scenarios, nothing else running | Windows, 3.13.3 | 391 of 391 checks, exit 0, 149 s |
| The same `projects` scenario with the page no longer asking again while the dialog is open (scratch mutation, restored) | Windows, 3.13.3 | the check of the folder filling the field fails, exit 1 |
| Wheel built from the working tree, `twine check` | Windows, 3.13.3 | holds `patchrondo/picker.py`; PASSED |
| `tools/check_publication.py` | Windows, 3.13.3 | exit 1, the same 6 findings as before (`.claude/`, `debug.log`, four images) |

**Not run, and why.** The macOS and Linux dialogs were not opened: no macOS
here, and installing `zenity` under WSL2 would change the system. Their
commands and answers are tested; the forms used are those of AppleScript's
`choose folder` (cancel -128, no user interaction -1713) and of `zenity`
and `kdialog` (exit status 1 on cancel). CI does not open dialogs either.

## The browser check waits for the run to end (November 7, 2026)

This section covers a working tree on top of `fa3e615`: `tools/ui_e2e.py`
(`Env.expect` and three checks of the `verification` scenario) and the
publication status in this file, PUBLISHING, ROADMAP and README. No runtime
file, test or protection changed.

**Cause.** With the sources of `fa3e615`, `--only verification` failed 4 of
7 runs, at one of four places: the first action after the pause (*The run is
working* listed first), a stop at the *Attach…* button that follows from it,
the only action after completion, and the timeline without *Task
completed*. A scratch probe sampled every 100 ms, from the pause, the run's
lock, its process marker, the API's actions and the page: the lock and the
marker went about 0.18 s after `paused` was saved, the page's header
followed at the next scan (0.5 s), its actions about 0.2 s later. A second
scratch harness ran the scenario with the hub's events and the page's store
logged: at each failure the store held the hub's last event number, the
connection was live and frames were drawn; the hub had not yet scanned
since the run left (0.43 s after its last event at the stop), and a fresh
`collect()` already said `paused`. The checks read the page once, inside
that window; the timeline comes from the task's detail, fetched apart from
the gate's view. Not a defect of the dashboard: it reports what the process
table says, applies events in order with gaps refused, and serializes each
fetch.

**Checks run** (November 7, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Chrome 156.0.8078.80 headless; WSL2 Ubuntu, Python
3.12.3, Git 2.43.0; scripted or synthetic providers only, no real provider
call, no provider CLI on PATH):

| Check | Platform | Result |
|---|---|---|
| `tools/ui_e2e.py --only verification`, sources of `fa3e615` | Windows, 3.13.3 | 7 runs: 3 passed, 4 failed (the places above) |
| `tools/ui_e2e.py --only verification` after the change | Windows, 3.13.3 | 20 runs, 31 of 31 checks each, exit 0 each (14–17 s) |
| The same with the backend offering *The run is working* for a completed task, then with a timeline that no longer follows the history (scratch mutations, restored) | Windows, 3.13.3 | each fails its own check only, exit 1 |
| `tools/ui_e2e.py`, all 13 scenarios, five times, nothing else running | Windows, 3.13.3 | 386 of 386 checks each, exit 0 each (134–135 s) |
| `tools/run_tests.py` (the whole suite) | Windows, 3.13.3 | 880 tests, 860 passed, 20 skipped, exit 0, 587 s |
| `tools/run_tests.py` | Windows, 3.11.3 | 880 tests, 860 passed, 20 skipped, exit 0, 546 s |
| `tools/run_tests.py` | WSL2, 3.12.3 | 880 tests, 859 passed, 21 skipped, exit 0, 233 s |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 340 of 340 removed protections detected, exit 0 |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10 checks, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 | 42 passed, 0 failed, 0 skipped, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | Windows, 3.13.3 | 30 passed, 0 failed, 12 skipped (POSIX signals), exit 0 |
| `python -m build` (build 1.6.1) and `twine check` (twine 7.0.0) | Windows, 3.13.3 | wheel and sdist built; both PASSED |
| Contents of both packages against `git ls-files` | Windows, 3.13.3 | no file outside the tracked ones besides generated metadata, no link, no `AGENTS.md`, no local path; the wheel holds the page, its CSS, JS and both images |
| Wheel installed in a new venv (3.11.3), sdist in another (3.13.3), outside the repository | Windows | 15 of 15 each: `pip check`, no dependency installed, import from site-packages, `--version` 0.2.1, `--help`, static files, `init`, `list`, `doctor` without CLIs, `bundle verify` refusing a file that is not a bundle, the dashboard serving its page, `app.js` and `rondo.webp` |
| `tools/check_publication.py` on the working tree | Windows, 3.13.3 | exit 1, 6 findings, as before: `.claude/` and `debug.log` (ignored, untracked, in no package), four images |
| `tools/check_publication.py` on `git archive HEAD` | Windows, 3.13.3 | exit 1, 4 findings: the four images |
| `py_compile` of `tools/ui_e2e.py`; `git diff --check`; line endings | Windows, 3.11.3 and 3.13.3 | exit 0; no whitespace error; LF only |

**The four images, reviewed by hand.** The two `.webp` files of the
interface hold only image chunks (`VP8X`, `ALPH`, `VP8`). The two PNGs of
`docs/assets` (in the repository, not in the packages) hold one `caBX`
chunk each: a C2PA manifest saying they were made with ChatGPT
(`gpt-image`), with creation times and an OpenAI certificate chain; no
path, account, e-mail or secret. The scanner reports binary files for
review by design; its exit status stays 1.

**Not run, and why.** The opt-in real-sandbox tests and
`test_coherence.py` with `PATCHRONDO_ALL_CHECKPOINTS=1` concern code that
did not change. No real provider was called.

## Bundle structure and untrusted ledger records (November 7, 2026)

This section covers a change on top of `1eb8056`: `bundle.py` (`REQUIRED`,
`SHAPES`, `_load`, `_shaped`, the checks of `verify` and `_agree`),
`evidence.py` (`parse`, `_named`, `listed`, `shallow`, `MAX_DEPTH`, the check
of an invalidation in `append`, `Ledger.last`, `outdated`), `provenance.py`
(`recorded`, `assess`), list fields read through `evidence.listed` in
`acceptance.py` and `app.py`; 10 new tests and one strengthened in
`tests/test_bundle.py`, `tests/test_acceptance.py` and `tests/test_gate.py`;
eight new mutation protections and two moved patterns in
`tools/recovery_checks.py`; ARCHITECTURE sections 14 and 19, USAGE and the
changelog. No gate rule, acceptance rule, event, pause, exit code or path to
`done` changed; `gate.py` and `core.py` are unchanged. The package version is
unchanged, 0.2.1.

**Asked for.** The user's "PATCHRONDO 0.35 — Security & Reliability Fix",
from an independent review of `1eb8056`: P1, a bundle verifier that may
accept an archive without its required parts; P2, an evidence ledger parser
that may raise on malformed invalidation records. Reproduce first, fix
minimally, add regression tests, no push.

**Audit.** HEAD was `1eb8056` with a clean working tree. Both findings were
reproduced on it with scripted agents (scratch scripts over the helpers of
`tests/test_bundle.py`, manifest hashes, digest and bundle ID recomputed):

| Finding | Reproduced | Observed on `1eb8056` |
|---|---|---|
| P1 | yes | Each of the seven files every export writes, removed from the archive and the manifest: `INTACT`. The gate, contract or validity file replaced by `null` or `[]`: `INTACT` (a contract that is not an object also skipped the anchoring of the ledger). Removed from the archive only: `INCOMPLETE` (`FILE_MISSING`), already correct |
| P2 | yes | `of` an integer, or a list holding an object or a list: `TypeError` in `evidence.parse`, so in the engine, the dashboard and `patchrondo bundle verify`. `of` a string, null or missing: no problem, and the record it meant kept counting |
| Next to P2 | yes | A later record reusing an invalidated record's ID made it count again. `criteria`/`covers`/`artifacts` that are not lists and a `cause`/`reason` that is not text raised `TypeError` (`validity_rows`, `recorded`, `assess`, `outdated`, `Ledger.last`). A ledger line or bundle JSON nested 100,000 levels raised `RecursionError`. A log naming its record through a list raised in `verify` |

An existing test (`LedgerTests.test_invalidation_is_a_later_record_and_files_are_hashed_here`)
fixes that an invalidation naming an unknown ID still invalidates the known
ones; a first version that made any unknown ID a problem broke it, and was
less conservative (the known records would have gone on counting). Unknown
and later IDs therefore name nothing, as before; only the shape is checked.

**Decisions.**

- A file of `REQUIRED` that the manifest does not list is `MODIFIED`
  (`REQUIRED_FILE_UNLISTED`): no export leaves it out, so the manifest was
  written again after the export. One listed and absent keeps `FILE_MISSING`
  (`INCOMPLETE`). The gate stays optional (`NO_GATE`).
- `NO_CRITERIA` (`INCOMPLETE`): an export declares this omission itself, so
  a bundle exported unchanged keeps its verdict; it closes the case of a
  contract edited so that the ledger's anchoring is not checked.
- A malformed invalidation is a problem of the ledger from that record on
  (gate `ERROR`, run restart, state unanchored), like a broken chain; what it
  does name of earlier records still stops counting.
- `MAX_DEPTH` 64: the deepest value seen while `test_bundle`,
  `test_gate`, `test_acceptance`, `test_provenance`,
  `test_verification_center` and `test_findings` ran (237 tests, measured
  through `evidence.shallow`) was 8 levels.

**Checks run** (November 7, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Git 2.50.1; WSL2 Ubuntu, Python 3.12.3, Git 2.43.0;
scripted or synthetic providers only, no real provider call, no provider CLI
on PATH under WSL2):

| Check | Platform | Result |
|---|---|---|
| `py_compile` of every changed Python file | Windows, 3.11.3 | exit 0 |
| New tests against the sources of `1eb8056` (only the new names they import added) | Windows, 3.13.3 | all 10 fail: 54 failures, 16 errors |
| `tools/run_tests.py -q` (the whole suite, one process) | Windows, 3.13.3 | 880 tests, OK, 20 skipped, exit 0, 1,217 s beside the protections run |
| `test_bundle`, `test_verification_center`, `test_gate`, `test_provenance`, `test_verification`, `test_acceptance`, `test_criteria_ui`, `test_coherence`, after the last edit | Windows, 3.13.3 and 3.11.3 | 61, 6, 35, 48, 52, 69, 10, 9 tests each, all OK; skipped 1 (`test_provenance`) and 4 (`test_verification`: other platform, real pytest) |
| `test_bundle`, `test_verification_center`, `test_provenance`, `test_gate`, `test_verification`, `test_coherence`, `test_acceptance` | WSL2, 3.12.3 | 61, 6, 48, 35, 52, 9, 69 tests, all OK; 2 skipped in `test_verification` |
| `test_coherence.py` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Windows, 3.13.3 | 9 passed in 120 s, exit 0 |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 340 of 340 removed protections detected, exit 0 |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10 checks, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 | 42 passed, 0 failed, 0 skipped, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | Windows, 3.13.3 | 30 passed, 0 failed, 12 skipped (POSIX signals), exit 0 |
| Bundles exported by the exporters of `1eb8056` and `8e548b0` (done task, summary and detailed; task from before the gate and the criteria), checked by both verifiers | Windows, 3.13.3 | same verdicts: `INTACT`, `INCOMPLETE`, `INCOMPLETE`; the old task's bundle gains the code `NO_CRITERIA` |
| Scratch fuzz: 3,000 resealed bundles with random values in every JSON file, the manifest and ledger records (chain recomputed) | Windows, 3.13.3 | no exception, no bundle without a required file `INTACT` |
| `tools/ui_e2e.py`, all 13 scenarios, twice | Windows, 3.13.3, Chrome 156.0.8078.80 headless | 338 of 339 and 385 of 386 passed, exit 1 both times (see below) |
| `tools/ui_e2e.py --only agents`, twice | Windows, 3.13.3 | 48 of 48, exit 0 both |
| `tools/ui_e2e.py --only verification`, four times each | Windows, 3.13.3 | this change: 2 passed, 2 failed; sources of `1eb8056`: 2 passed, 2 failed |
| `tools/check_publication.py` | Windows, 3.13.3 | exit 1, 6 findings, all pre-existing: `.claude/` and `debug.log` (ignored local files), four unchanged images for manual review |

The browser check failed one check in each full run, in different
scenarios: `agents` once (`TypeError: Failed to fetch` in the page), and
`verification` once (*the timeline keeps the earlier BLOCKED decision as
history*). `agents` passed alone twice. The `verification` checks that fail
(that, and *after completion only the export is offered*, which saw *The
run is working*) read the page right after the task completes without
waiting for the run's end to reach it, and fail as often with the sources
of `1eb8056`: a race of the tool, not of this change, left as it is. The
browser check is therefore FAILED for this round, with the cause stated.

**Not run, and why.** Package build and `twine check` belong to CI. The
opt-in real-sandbox tests concern the environment check, which did not
change. No real provider was called.

**Limits.** Hashes are integrity, not authenticity: a forger who rewrites
every file consistently, the ledger chain included, is not detected, and
opaque payloads (history, check results, references) are compared with
nothing. A malformed record the task state never saw leaves the records
before it counting for readers that do not consult the gate (the criteria
page shows them beside the ledger's problem); the gate is `ERROR` and a run
starts the ledger again. A restart record's `generation` is not checked: a
hand-written one could make `append` give IDs outside `RECORD_ID`.

---

[Next · Verification Center and evidence bundles (November 5, 2026)](2026-11-verification.md)
