[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## Criteria records kept when they cannot be read (October 16, 2026)

This section covers changes to `acceptance.py`, `core.py` (`_acceptance`,
`_keep_unread`) and `evidence.py`, with their tests and four new mutation
protections, developed on top of `d4c0ecd`. The package version is unchanged,
0.2.1.

**The request.** A task contract was asked for: a typed, versioned record of
the criteria of a task, saved with it and read back, with IDs unique in the
task, statuses that only evidence can make verified, references to real
evidence, and older tasks that still load without one. The `acceptance`
record of section 14 of the architecture is that record: `Acceptance` and
`Criterion` dataclasses, `acceptance.VERSION`, saved in the atomic write of
`state.json`, with `evidence` naming records of the hash-chained ledger and
statuses judged only from it. Nothing parallel to it was added. The fields
asked for map onto it: the task is the `state.json` that holds the record
(`id`), the contract version is `version`, creation and update are
`planned_at` and `updated_at`, a criterion's description is `text`, who
verifies it is `verifier` (`reviewer`, `runtime`, `user`) with its
`categories`, and its evidence references are `evidence`.

**What was missing.** Two gaps were found by reading the code:

- A record that `Acceptance.load` refuses, such as one written with a later
  schema version, was replaced by one read back from `task.md` at the next
  run or check (`core._acceptance`); only the first 300 characters of the
  reason survived, in the `acceptance_planned` event. It is now kept aside
  unchanged, with the task, the time and the reason, in
  `acceptance.unread-<digest>.json` in the task folder, written atomically
  before the state that replaces it. The name comes from the record, so a run
  stopped before it saved the replacement does not keep it twice.
- `load` accepted a criterion saved as `VERIFIED` that names no evidence, an
  evidence reference that is not a ledger record ID, and `version: true`
  (equal to 1 in Python). `refresh` never carried such a status into a
  decision, but the command line, `report.md` and the task page show saved
  statuses. All three are now refused. Every version of `acceptance.py` since
  `303a8d3` reaches `VERIFIED` only when each kind of proof a criterion needs
  has records, and every criterion needs at least one, so no record the
  engine saved is affected.

The decisions of the loop are unchanged: a record that cannot be read was
rebuilt from `task.md` with nothing verified before this change, and still is.

**Tests.** In `tests/test_acceptance.py` (585 tests in all), one test is new
(`test_a_status_that_was_saved_verifies_nothing`) and one was extended and
renamed
(`test_a_record_that_cannot_be_read_is_kept_aside_and_rebuilt_with_nothing_verified`:
an edited record and one of schema version 2 with a field this version does
not know, each met twice and kept once). Two were extended: the refused shapes
of `test_a_saved_record_that_is_not_one_is_refused`, and, in
`test_criteria_and_evidence_survive_a_restart`, a JSON round trip of the saved
record with every evidence reference found in the ledger and counting. Run on
native Windows with Python 3.13.3 against the sources of `d4c0ecd`, the
renamed test failed (1 failure, 2 errors: nothing was kept) and so did the
refusal test (1 failure, at the message that names the version); the previous
`load` accepted each of the three newly refused shapes. Each of the four new
protections was run alone before the full set and detected.

Validation on October 16 and 17, 2026, on the final code. In WSL2,
`~/.local/bin` and `/usr/local/bin` were removed from `PATH`, and
`shutil.which` found neither `claude` nor `codex`:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 585 tests, 574 passed, 11 skipped, 313.504 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 585 tests, 574 passed, 11 skipped, 274.267 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 585 tests, 567 passed, 18 skipped, 151.879 s | 0 |
| Protections | WSL2, Python 3.12.3: 157 of 157 removed safeguards detected, 0 missed (four of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.11 s after the planned time | 0 |
| Browser, all twelve scenarios, first run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 320 passed, 1 failed | 1 |
| Browser, all twelve scenarios, second run | The same: 353 passed, 0 failed | 0 |
| Publication scanner | 118 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

**The failure of the first browser run.** In the `criteria` scenario the task
created from the form was saved in the project the previous scenario had
registered (`tuned`), not in the project the form was opened for, so the tool
did not find its `state.json` and the scenario stopped there. The form takes
the project named in its address only once the page knows that project
(`static/js/views/newtask.js`); that project had just been registered through
the API, and otherwise the form falls back to the project of its draft or the
selected one. Nothing in this change takes part in that choice. The second
run passed every check. The race is not corrected here.

The scanner is not a clean pass: `debug.log` is an ignored one-line message
of Chrome's crash reporter from October 8, 2026, and the images need manual
review as before. Every provider was scripted: no model was called. Under the
rule of October 17, 2026 (changelog, "Validation responsibilities"), the
package build and `twine check` were not run here. The opt-in tests in the
real Codex sandbox were not run: the environment check did not change.

## A change to the code only for what the code can satisfy (October 16, 2026)

This section covers changes to `acceptance.py`, `report.py` and
`static/js/views/task.js`, with their tests, the synthetic reviewer of
`tools/ui_e2e.py` and three new mutation protections, developed on top of
`b9e5283`. The package version is unchanged, 0.2.1.

**The defect.** A review of `b9e5283` found that the reviewer could still send
the developer criteria it cannot satisfy. `settle_review` counted a
`CODE_CHANGES_REQUIRED` outcome for any criterion, also one the plan gives to
the user, such as "Verificare la mod dentro Mod Organizer 2" (classified as
integration with an external application, verified by the user). An approval
with that outcome became a request for changes, and a request for changes
whose only reason it was stayed one: only an outcome that hands a criterion
over allowed the settlement. `feedback_parts` then showed the entry to the
developer as its work, while the same criterion was listed under "Not work for
the developer". Each iteration asked again for the same thing, until
`max_iterations_reached`.

**Changes.** `CODE_CHANGES_REQUIRED` now counts only for a criterion a change
to the files can satisfy (`Acceptance.for_reviewer`, a criterion that needs
`edit`, also after a review handed it over). For any other it is kept with
the criterion as the reviewer's opinion, listed in the settled answer's
`refused_changes`, and changes neither the verdict nor the plan. A request for
changes with nothing else in it is settled as an approval
(`no_code_change_requested`); `feedback_parts` sends the developer such an
outcome only for a criterion of the reviewer. The reviewer's instructions say
which criteria take that outcome, and the task page and `report.md` name the
refused changes. An issue of kind `CODE_CHANGES_REQUIRED` names no criterion
and still sends the code back: that is unchanged.

**Regression tests.** Two were added to `tests/test_acceptance.py` (584 tests
in all):
`test_a_change_to_the_code_counts_only_for_a_criterion_a_change_to_the_files_can_satisfy`
and
`test_a_change_asked_for_a_check_only_a_person_can_do_does_not_go_back_to_the_developer`.
Run against the previous `acceptance.py` and `report.py` on native Windows
with Python 3.13.3, both failed: the engine test found the task `blocked` at
the review after six iterations instead of paused at `validate` after one
developer and one reviewer call (1 failure), and the unit test failed in its
two subtests and in the rest of its body, where the settled answer had no
`refused_changes` (3 errors). In `tools/ui_e2e.py` the synthetic reviewer
can now be given a verdict and outcomes, and the `criteria` scenario has it
answer `CHANGES_REQUESTED` with `CODE_CHANGES_REQUIRED` for its Mod Organizer
2 criterion. Its existing checks (one developer call, one reviewer call, the
pause at Validate) and three new ones cover the defect through the
interface. Run from a copy of the repository with the previous
`acceptance.py` and `report.py`, the task ended blocked and the scenario
failed (10 passed, 1 failed, exit status 1). Each of the three new
protections, and the one whose pattern changed, was also run alone before the
full set and detected.

Validation on October 16, 2026, on the final code. In WSL2, `~/.local/bin`
and `/usr/local/bin` were removed from `PATH`, and `shutil.which` found
neither `claude` nor `codex`:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 584 tests, 573 passed, 11 skipped, 303.700 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 584 tests, 573 passed, 11 skipped, 276.934 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 584 tests, 566 passed, 18 skipped, 152.175 s | 0 |
| Protections | WSL2, Python 3.12.3: 153 of 153 removed safeguards detected, 0 missed (three of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (interruption and stale-lock scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.12 s after the planned time | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed | 0 |
| Build and `twine check` | Native Windows: sdist and wheel of 0.2.1 built outside the repository; both passed | 0 / 0 |
| Publication scanner | 118 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass. Every provider was scripted: no model was
called. The opt-in tests in the real Codex sandbox were not run:
`environment.py`, `preflight.py`, `winacl.py`, `repair.py` and
`core._environment` did not change. Whether a real reviewer still marks such
a criterion `CODE_CHANGES_REQUIRED` after the new instruction has not been
checked with an authorized call; when it does, the outcome is recorded and
refused, and nothing goes back to the developer.

## The review settled by kind, with an outcome for each criterion (October 14, 2026)

This section covers changes to `acceptance.py`, `core.py`, `report.py` and
`static/js/views/task.js`, with their tests, the scripted reviewers of the
tests and tools, and eight mutation protections, developed on top of
`b376702`. The package version is unchanged, 0.2.1.

**Two gaps in the acceptance engine.** First, an approval was turned into a
request for changes only by an issue of severity `high` or `critical`: a
`low` or `medium` issue that the reviewer itself had marked
`CODE_CHANGES_REQUIRED` left the code approved, and the schema offered no
kind for a remark that asks for nothing. Second, a criterion the reviewer did
not list was verified by any approval of the code as a whole
(`_Proofs.proves`), for every task: an approval with an empty `criteria`
list, which the schema allows, verified every criterion of the reviewer
without a word about any of them.

**Changes.** `acceptance.requires_change` decides from the kind of an issue
when it has one, whatever its severity, and from `high` or `critical` only
for an issue without a kind. A new kind, `OBSERVATION`, asks for no change,
never blocks an approval and is sent to nobody. For a task whose criteria
were given when it was created (`Acceptance.explicit_outcomes`), an approval
that gives no outcome to a criterion of the reviewer raises
`IncompleteReview` before anything of the answer is applied; the loop turns
it into an `invalid_review` pause at the review checkpoint, and a Resume asks
for the review again. Such a criterion is no longer proved by the approval,
and `refresh` withdraws an approval of the code whose record leaves one out,
so a task that was approved that way before the change has its code reviewed
again, without a new development step. A task read back from its `task.md`
keeps the earlier rule.

**Effect on the existing tests.** With the runtime change alone, the Windows
suite with Python 3.13.3 had 74 failures and 1 error out of 578 tests: the
scripted reviewers approved without `criteria`, which the schema given to the
CLIs requires, and those approvals now pause. The scripted reviewers in
`tests/support.py`, nine test modules, `tools/reliability_e2e.py` and
`tools/ui_e2e.py` now give an outcome to each criterion their prompt lists
when they approve, as a reviewer bound to the schema does. In
`tests/test_acceptance.py`, `test_a_review_without_outcomes_still_covers_the_code_as_a_whole`
was replaced by
`test_an_approval_that_leaves_a_criterion_without_its_outcome_is_asked_for_again`;
the test of a task created before criteria were tracked now has its reviewer
answer without outcomes; the test of an edited ledger now forges a record
that differs from the real one (the real approval already lists both
outcomes); the schema test lists `OBSERVATION`. The pattern of one existing
protection follows the new indentation of `settle_review`'s call.

**Regression tests.** Four were added (582 tests in all):
`test_the_kind_of_an_issue_decides_over_its_severity`,
`test_an_approval_gives_each_criterion_of_the_reviewer_an_outcome_of_its_own`,
`test_only_a_task_read_back_from_its_task_md_lets_an_approval_cover_what_it_left_out`
and
`test_an_approval_saved_without_an_outcome_for_each_criterion_has_the_code_reviewed_again`.
Run with the new tests against the previous `acceptance.py`, `core.py` and
`report.py` on native Windows with Python 3.13.3, the five new and replaced
tests failed: a `low` `CODE_CHANGES_REQUIRED` issue stayed `APPROVED`, an
observation was listed to the developer as somebody else's work, the replaced
engine test found the task done where it expects the pause, and the rest
stopped on the API that did not exist (2 failures and 7 errors over their
subtests). Each of the eight new protections was also run alone before the
full set and detected.

Validation on October 14 and 15, 2026:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 582 tests, 571 passed, 11 skipped, 292.827 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 582 tests, 571 passed, 11 skipped, 263.404 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 582 tests, 564 passed, 18 skipped, 161.942 s | 0 |
| Protections | WSL2, Python 3.12.3: 150 of 150 removed safeguards detected, 0 missed (eight of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (interruption and stale-lock scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 155.0.8059.79 headless: 350 passed, 0 failed | 0 |
| Build and `twine check` | Native Windows: sdist and wheel of 0.2.1 built outside the repository; both passed | 0 / 0 |
| Publication scanner | 118 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass. Every provider was scripted: no model was
called. The opt-in tests in the real Codex sandbox were not run:
`environment.py`, `preflight.py`, `winacl.py`, `repair.py` and
`core._environment` did not change. Whether a real reviewer gives every
criterion an outcome, and how often an approval would now be asked for again,
has not been checked with an authorized call: an incomplete approval costs a
Resume and a new review, never a verified criterion.

## Refused writes answered on Windows (October 14, 2026)

This section covers a correction to `ui.py`, its regression test in
`tests/test_ui.py` and its mutation protection, developed on top of
`303a8d3`. The package version is unchanged, 0.2.1.

**What CI found.** In run 38630375033 for `303a8d3`, the job for Python
3.13.15 on `windows-latest` failed with one error out of 577 tests:
`test_ui.ProtectionTests.test_every_api_route_requires_the_session_token`,
for `POST /api/projects/P-00000000/tasks/T-000000000000/run` with the token
`wrong`. Reading the status line of the answer raised `ConnectionAbortedError:
[WinError 10053]`. The other five jobs ran the same test and passed, as did
the native Windows runs recorded for the acceptance engine below.

**Cause.** `http.client` writes the headers of a request and its body with
two separate calls. The test server runs in a thread of the same process, so
it can read the headers, refuse them with 401 and close the connection before
the client writes the body. That body then meets a closed socket, the server's
system answers with a reset, and Windows discards the answer the client has
received but not read. Every write refused on its headers (token, Host,
Origin, content type, size) was exposed; a browser would have shown a network
error instead of the refusal. The server is the one of 0.2.0; the route that
failed is not new.

**Correction.** `DashboardServer.shutdown_request` closes only the sending
side after the answer, then reads and discards what the client still sends,
at most `MAX_BODY` (256 kB) and for at most `LINGER_SECONDS` (two seconds) in
all, until the client closes; then the connection is closed. No check moved
and no refused body is parsed. The handler threads are daemon threads, so the
wait never delays the closing of the dashboard.

**Regression test.**
`test_a_refused_write_is_answered_when_its_body_arrives_after_the_answer`
sends the headers with a wrong token, waits until the answer has arrived and
the server has finished with the request, then sends the body. Against the
previous `ui.py` it failed 5 times out of 5 on native Windows with Python
3.13.3 and the same `ConnectionAbortedError` (WinError 10053). On WSL2 with
Python 3.12.3 the previous server let the answer through but the reset stayed
recorded on the socket: the test's check of `SO_ERROR` failed 5 times out of
5 with 32 (`EPIPE`). With the correction it passed 5 times out of 5 on both.
The first version of the test, which held the body in the server's buffer
while the headers were checked, passed against the previous code and was
replaced. The protection check removes the wait and expects
`test_ui.ProtectionTests` to fail.

Validation after the correction, on October 14, 2026:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 578 tests, 567 passed, 11 skipped, 361.402 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 578 tests, 567 passed, 11 skipped, 329.756 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 578 tests, 560 passed, 18 skipped, 159.303 s | 0 |
| Protections | WSL2, Python 3.12.3: 142 of 142 removed safeguards detected, 0 missed (one of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (interruption and stale-lock scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 155.0.8059.79 headless: 350 passed, 0 failed | 0 |
| Build and `twine check` | Native Windows: sdist and wheel of 0.2.1 built outside the repository; both passed | 0 / 0 |
| Publication scanner | 115 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass. Every provider was scripted: no model was
called. The opt-in tests in the real Codex sandbox were not run:
`environment.py`, `preflight.py`, `winacl.py`, `repair.py` and
`core._environment` did not change. Windows Server on GitHub's runners was
not reproduced locally; the failure is a race, so a passing run does not
show its absence. What shows that this cause is removed is the regression
test, which forces the order in which the body arrives.

## Capability and acceptance engine (October 13, 2026)

This section covers three new modules (`acceptance.py`, `capabilities.py`,
`evidence.py`), their use in `core.py`, the criteria routes of the interface
and its *Criteria and checks* section, developed on top of `b7347fe` and
validated on the computers named in the table below. The package version is
unchanged, 0.2.1. [Architecture, section 14](../../ARCHITECTURE.md#14-acceptance-criteria-capabilities-and-evidence)
describes the design.

**What was wrong.** A task's criteria were lines of text, the reviewer had one
verdict for everything, and every `CHANGES_REQUESTED` went back to the
developer. A release task of another project had used six iterations that
way: its developer had file tools only and was asked each time for downloads,
a C++ build, real inference, archives, a pull request and a check inside
another program, while its code was correct and its tests passed. Measured
with scripted providers on `b7347fe`: a task with the criteria "feature.txt
contains good" and "Verified inside Mod Organizer 2", passing tests and a
reviewer that answers `CHANGES_REQUESTED` with no issue, saying only that
nobody verified it in that program, made **six developer and six reviewer
calls**, wrote 38 events and ended `blocked` with `max_iterations_reached`.

**What changed.** The same task now makes **one developer and one reviewer
call**: the backend settles the answer as an approval of the code (it named no
change to the code), the first criterion is verified by the review, the second
waits for a check by the user, and the task pauses at `validate` with
`awaiting_validation` after 9 events. Two further resumes return the saved
state. Attaching the evidence of that check and resuming completes the task
with no further call.

**What was kept.** For a task whose criteria are about the code and its tests,
the provider calls, the checkpoints and the history are those of `b7347fe`:
the 514 tests that existed before pass with no expectation changed. Two were
added to, both in `tests/test_ui.py`: the new routes in the token test and the
sample task with criteria in the demo test. In the browser tool two
expectations follow the page: six workflow steps, and *Criteria and checks* as
the tab after *Overview*. The reviewer's schema gained two required fields;
`parse_review` still accepts an answer without them, which every scripted
provider of the existing tests and tools gives. The test consent, the
environment check, the frozen agent settings and quota recovery are untouched:
the 115 earlier removed protections are all still detected.

**Decisions that are not obvious.**

- A request for changes with no issue about the code and no criterion marked
  as needing a change to the code, while every criterion of the developer is
  satisfied or handed over, is settled as an approval of the code. It is read
  from the structured answer only. `BLOCKED` is never settled into anything
  else.
- An outcome of the reviewer may move a criterion from "the reviewer reads the
  code" to "the user checks it", and back when a later review judges the code
  itself. It never verifies a criterion that needs a command, a decision or a
  person.
- A task that returns from `validate` to `test` with unchanged files is not
  reviewed again. If the commands then fail, the approval is withdrawn.
- A saved state without criteria gets them from `task.md` with nothing
  verified, and a review that was about to start waits for the tests to run
  again: saved test results were never evidence.
- An authorization runs nothing. It records that the user takes an operation
  on themselves.

**Regression tests.** `tests/test_acceptance.py` (55 tests) and
`tests/test_criteria_ui.py` (8 tests) cover classification, capability
detection, the ledger, the settling of a review and ten engine scenarios: a
Python task verified by review and tests; a missing compiler; a developer
without a shell while PatchRondo runs the tests; a check only a person can
do, with three resumes that change nothing; approved code with packaging
missing; a restart in another process; evidence invalidated by a changed file
and by a changed artifact; a denied authorization; tasks created before
criteria were tracked; and a review that names a real defect together with an
outside check. Twenty-six removed protections were added, 141 in all, and each
is detected: among them a criterion verified without its evidence, a
statement accepted alone, the reviewer verifying what is not its to verify,
evidence about other files still counting, an edited ledger trusted, approved
code completing a task with open criteria, and a run started by an action when
it would call an agent.

**Defects found by these checks and fixed before the final round.**

- The workflow bar, with a sixth step, overflowed its card at 1024 pixels: the
  browser's layout scenario failed. Below 1080 pixels each label now sits
  under its node.
- A first version of the API tests replaced `subprocess.Popen` to observe a
  run start, which also broke the Git calls of the action under test. The
  tests now use a child process that leaves a mark, as the environment tests
  do.
- The message of the pause said that every open criterion needed an
  authorization when only one did.

Validation on October 13, 2026, after the last change to runtime code, tests
and tools:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 577 tests, 566 passed, 11 skipped, 377.708 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 577 tests, 566 passed, 11 skipped, 355.767 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 577 tests, 559 passed, 18 skipped, 154.664 s | 0 |
| Protections | WSL2, Python 3.12.3: 141 of 141 removed safeguards detected, 0 missed (26 of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (interruption and stale-lock scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 154.0.8037.99 headless: 350 passed, 0 failed (33 in the new `criteria` scenario) | 0 |
| Build and `twine check` | Native Windows: sdist and wheel of 0.2.1 built outside the repository; both passed; the three new modules and `criteria.js` are in both | 0 / 0 |
| Publication scanner | 115 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass. Every provider was scripted: **no model was
called** and no plan quota was used. No real CLI was started in this round.
The opt-in tests of the reviewer preflight in the real Codex sandbox were not
run: `environment.py`, `preflight.py`, `winacl.py`, `repair.py` and
`core._environment` did not change.

**Not verified.**

- The review answer with `issues[].kind` and `criteria` has been produced by
  scripted providers only. Whether Claude Code 2.1.295 and codex-cli 0.161.0
  accept the larger schema with `--json-schema` and `--output-schema`, and how
  well a real reviewer follows the outcomes, has not been checked with an
  authorized call. `tools/provider_e2e.py` was not run with
  `--authorize-provider-calls`.
- The task that showed the problem was not run again: its criteria were used
  as classification examples, and the loop was reproduced with scripted
  providers.
- macOS and Linux outside WSL2 were not used. The browser checks ran in Chrome
  on native Windows only.

**Limits.**

- PatchRondo runs only the commands a project configured and allowed. A
  criterion about a build or a package is verified by PatchRondo only when
  such a command is among them; otherwise the user does it and attaches the
  evidence. Downloads and publication are always the user's.
- Classification is a list of patterns for English and Italian and can be
  wrong in both directions. A tag corrects it when the task is created; the
  kind of a criterion cannot be changed afterwards.
- A check by the user is a statement with a reference that PatchRondo does not
  open, or a file it hashed. The ledger makes edits visible and does not
  prevent them.
- A task created before this, and paused at a review, runs its tests again
  before that review.

## Test consent before the review (October 13, 2026)

This section covers a change to the state machine in `core.py`, developed on
top of `77cdc14` and validated on the computers named in the table below. The
package version is unchanged, 0.2.1.

**What was wrong.** With tests not enabled, a task was developed, reviewed
once and then paused with `tests_disabled` at the test checkpoint. Each Resume
without the consent repeated the skipped test stage and called the reviewer
again. Measured with scripted providers on `77cdc14`: four runs of one task
made one developer and four reviewer calls and grew the history from 7 to 22
events.

**What changed.** Missing consent is a prerequisite and stops the loop before
the review: `_test_stage` saves the skipped entry, keeps the phase `test` and
raises `tests_disabled`. A run that finds that pause while tests are still not
enabled returns the saved state under the lock, before `run_started`. A saved
`review` checkpoint whose tests were disabled afterwards goes back to `test`
the same way. The same four runs now make one developer call and leave five
events.

**What was kept, and how.** A first version of the change paused before the
reviewer's environment check, so a task whose worktree the reviewer could not
read reported `tests_disabled`: the access problem would have been found only
after the consent. That contradicted
`test_an_access_problem_is_not_hidden_behind_disabled_tests`, and it was
corrected in the engine, not in the test: `_test_stage` runs the reviewer's
check before it raises. The test keeps its first assertions and now also
asserts that the review never starts and that a further Resume inspects
nothing. The other expectations that changed are intended:

- `test_workflow`: `tests_disabled` in place of `stale_tests` when tests are
  disabled at a saved review checkpoint. The test now also asserts that the
  passed results are replaced by a skipped entry and that, with the settings
  restored, the tests run again before the one reviewer call. A changed
  command still gives `stale_tests`.
- `test_recovery`: one provider call in place of two for a `tests_disabled`
  pause, still with no wait and no retry plan.
- `tools/provider_e2e.py` and its tests: without `--run-fixture-tests` the run
  makes one developer call per pairing; the three reviewer checks are `not
  exercised` and counted in the result line, and a review seen in such a run
  fails the check. With the flag the developer and the reviewer are checked as
  before; the tests of a silent CLI and of a reviewer that edits the worktree
  use it.
- Browser `start` scenario: one developer call before the consent, and the
  reviewer called once, after it.

**Regression tests.** The three workflow tests of the change fail against
`core.py` of `77cdc14` (23 tests, 3 failures, exit status 1). Three removed
protections were added, 115 in all: the reviewer called without the consent,
a Resume that starts a run again, and the access problem hidden behind the
consent.

Validation on October 13, 2026, after the last change to runtime code, tests
and tools:

| Check | Platform and result | Exit status |
|---|---|---|
| Full unittest suite | Native Windows, Python 3.13.3: 514 tests, 503 passed, 11 skipped, 307.041 s | 0 |
| Full unittest suite | Native Windows, Python 3.11.3: 514 tests, 503 passed, 11 skipped, 305.422 s | 0 |
| Full unittest suite | WSL2 kernel 6.6.87.2, Python 3.12.3: 514 tests, 496 passed, 18 skipped, 157.370 s | 0 |
| Protections | WSL2, Python 3.12.3: 115 of 115 removed safeguards detected, 0 missed (3 of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (interruption and stale-lock scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Browser, all eleven scenarios | Native Windows, Python 3.13.3, Chrome 154.0.8037.99 headless: 317 passed, 0 failed | 0 |
| Preflight in the real Codex sandbox (opt-in) | Native Windows, codex-cli 0.161.0, Python 3.13.3 and 3.11.3: 5 tests passed on each | 0 / 0 |
| Build and `twine check` | Native Windows: sdist and wheel of 0.2.1 built outside the repository; both passed | 0 / 0 |
| Publication scanner | 109 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass. Every provider was scripted: **no model was
called** and no plan quota was used. The only real CLI started was Codex's
sandbox self-check in the opt-in tests, which takes no prompt.

**Not verified.** `tools/provider_e2e.py` was not run with
`--authorize-provider-calls` after this change, so its new output has been
seen with simulated CLIs only, and the two runs of October 10, 2026 recorded
below describe the earlier behavior (one review with the fixture's tests
disabled). macOS and Linux outside WSL2 were not used.

**Limit.** A project with no test commands now gets no review at all until
tests are enabled; before this change it got one review that could not
approve.

---

[Next · Agent settings (October 12, 2026)](2026-10-agents.md)
