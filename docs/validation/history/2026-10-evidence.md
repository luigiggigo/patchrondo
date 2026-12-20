[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## The four records checked together (October 17, 2026)

This section covers changes on top of `14d7b86`, which holds the workflow
events of the next section: `report.py`, the task page (`static/js/tasks.js`,
`components.js`, `views/task.js`, `views/live.js`), the new
`tests/test_coherence.py`, three new mutation protections and the `criteria`
scenario of `tools/ui_e2e.py`. No module of the engine changed (`core.py`,
`acceptance.py`, `findings.py`, `history.py`, `evidence.py`,
`recovery.py`). The package version is unchanged, 0.2.1.

**The audit.** The paths that join the acceptance record, the findings, the
history and the evidence ledger were read, and one review was followed
through all four: `review_completed` names its `review` record, which names
the outcome given to each criterion and the findings of its issues; each
finding names the records that reported it, and `Findings.reviews` names
each record once; `code_approved` names the approving record and the
findings it made wait for a verification. The criteria name the records
that count for them. Nothing in the engine was found to name a wrong
record, to count an invalidated one, to invent a review, to resolve a
finding or to take a list cut short for the whole of it.

**Defects found and fixed.**

- `report.md` read `at`, `iteration` and `event` of each entry of the
  history without checking. With an entry that is not an event in
  `state["history"]`, which `history.append` numbers past, `render_report`
  raised `TypeError`; reproduced against the sources of `14d7b86` on native
  Windows with Python 3.13.3: a run ended with that error right after saving
  its pause, `attach_evidence` raised after writing its record, and no report
  was written. The state stayed as saved. The report now lists such an entry
  as one, a field an event lacks as "unknown", and a history that is not a
  list as one that cannot be read.
- The task page showed "Tests passed" for a `tests_completed` with no
  statuses, unknown ones, or a list cut at 100 entries (whose last entry,
  the failure, would be past the cut), and a check by the user whose event
  had no result as passed. Both now say that the event does not tell. An
  event saved in part says which lists were cut and how long each was; the
  timeline says how many saved entries are not events instead of leaving
  them out, and a history that is not a list, or is null, no longer stops
  the page or reads as empty.

**Reading improvements.** The history of `report.md` gives each event its ID
and the verdict, records and findings it names, "(this event lists 100 of
120)" for a list saved in part. The issues of the last review, in the
report and on the Review tab, show the finding each was recorded under.

**Older sources.** Tasks were made with the real sources of `d4c0ecd`
(before findings and workflow events) at nine points (done, blocked, paused
at develop, test, review and validate, interrupted, waiting for an
authorization, crashed after a review record) and of `624f60e` (0.2.1,
before criteria) at six, with scripted providers, and resumed with these
sources: all fifteen ended or stayed as they were, older events unchanged,
new IDs numbered past them, every review rebuilt from its event with no
broken link. The same nine scenarios made with these sources and passed
through `downgrade` of `tests/test_coherence.py` matched the `d4c0ecd`
tasks field by field, state and ledger, except for what changes from run to
run (times, task IDs, paths, hashes, commits of the test repository).

**Tests.** `tests/test_coherence.py`, nine tests: A, a problem corrected over
three iterations, its ID kept through other words, a new finding and the
approval; B, approved code waiting for a check in another program, a
download and a publication, without another iteration; C, crashes before
and after eight checkpoints, a quota pause of the reviewer, evidence
invalidated and the ledger started again, the iteration limit; D, a task as
`d4c0ecd` would have left it, at three points; E, a review of 120 problems;
and entries of the history that are not events. Run against the
`report.py` of `14d7b86`, four failed (the anomalies with `TypeError`, the
report's references in A, B and E) and the five about the engine passed.
With `PATCHRONDO_ALL_CHECKPOINTS=1` the crash test covered 46 points, before
and after every checkpoint of the scenario: each resumed to the same
statuses and findings, with at most one step asked again, at most one
record named by nothing, the check of the person recorded once and the
history saved before the crash kept. Each new protection was run alone on
native Windows and detected.

Validation on October 17, 2026, with `PATH` filtered so that
`shutil.which` found neither `claude` nor `codex`:

| Check | Platform and result | Exit status |
|---|---|---|
| `test_coherence`, `test_acceptance`, `test_findings`, `test_history`, `test_workflow`, `test_recovery`, `test_cli`, `test_integration_cli`, `test_ui`, `test_criteria_ui`, `test_frontend`, `test_live_activity`, `test_recovery_checks`, `test_browser_tools` | Native Windows, Python 3.13.3: 318 tests, 316 passed, 2 skipped, 279 s | 0 |
| The same modules | Native Windows, Python 3.11.3: 318 tests, 316 passed, 2 skipped, 326 s | 0 |
| `test_coherence` crash test, `PATCHRONDO_ALL_CHECKPOINTS=1` | Native Windows, Python 3.13.3: 46 crash points, 59 s | 0 |
| Protections | WSL2, Python 3.12.3: 219 of 219 removed safeguards detected, 0 missed (three of them new), 416 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 355 passed, 0 failed, about 138 s | 0 |
| Publication scanner | 123 files checked; the same five findings as in the next section | 1 |

Every provider was scripted: no model was called. Under the rule of October
17, 2026, the full unittest matrix, the package build and `twine check` were
not run here; neither were the opt-in tests in the real Codex sandbox, since
the environment check did not change.

## Workflow events that say what they cut (October 17, 2026)

This section covers changes on top of `c27e61f`, which holds the versioned
workflow events of the next section: `history.py`, `tests/test_history.py`
and three new mutation protections. The package version is unchanged, 0.2.1.

**The review of `c27e61f`.** It found one problem, reproduced against the
sources of `c27e61f`: an event kept the first 100 entries of a list and did
not say that it had cut one. A review of 120 problems recorded 120 findings,
and its `review_completed` listed 100 of them in `finding_ids` and
`new_findings` with `unrecorded_issues` 0, as if the review had recorded
only those. The findings and the ledger's `review` record kept all 120.

**Changes.** The limit of 100 entries stays. `history.append` notes each
list or object it cuts, with its path (`finding_ids`, or `table.rows` inside
a detail) and how many entries it had, and one past the third level that it
drops. An event with such a cut carries them in `truncated`, a field that
`append` sets and a detail cannot (it is reserved, like the other fields of
the event). An event with nothing cut has no `truncated`, so events saved
before are read as they are.

**Tests.** In `tests/test_history.py`, a new engine test: a review of 120
problems, whose `review_completed` keeps 100 IDs with `"truncated":
{"finding_ids": 120, "new_findings": 120}`, while the findings and the
ledger record keep 120, and whose approval puts all 120 in
`pending_verification`, with `"truncated": {"pending_verification": 120}`.
The test of the bounds checks the paths and lengths of a list, a list inside
a list, an object and a value past the third level, and that a list of
exactly 100 entries gets no `truncated`. Run on native Windows with Python
3.13.3 against the `history.py` of `c27e61f`, both failed (`KeyError:
'truncated'`). Each of the three new protections, and the protection whose
pattern followed the changed line, was run alone on native Windows and
detected.

Validation on October 17, 2026, of these changes, with `PATH` filtered as
in the next section; `shutil.which` found neither `claude` nor `codex`, and
no new file appeared under `~/.claude/projects` or `~/.codex/sessions` after
the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| The unittest modules of the next section | Native Windows, the system Python 3.13.3: 439 tests, 435 passed, 4 skipped, 473 s | 0 |
| `test_history`, `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery`, `test_recovery_checks` | Native Windows, Python 3.11.3: 208 tests, 207 passed, 1 skipped, 217 s | 0 |
| Protections | WSL2, Python 3.12.3: 216 of 216 removed safeguards detected, 0 missed (three of them new), 443 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, 133 s | 0 |
| Publication scanner | 122 files checked; the same five findings as in the next section | 1 |

Every provider was scripted: no model was called. Under the rule of October
17, 2026, the full unittest matrix, the package build and `twine check` were
not run here; neither were the opt-in tests in the real Codex sandbox, since
the environment check did not change.

## Versioned workflow events (October 17, 2026)

This section covers changes on top of `bd6536b`: the new module
`history.py`; `core._event`, `_reviewed` and the events of the review, of
the approval, of an invalidation and of a ledger started again in
`core.py`; `recovery._audit`; `tests/test_history.py`; seven new mutation
protections and the pattern of one existing protection. The package version
is unchanged, 0.2.1. The request was the third step of the user's plan for
0.3, "Structured Workflow Events".

**What existed.** `state["history"]` was written by `core._event` and
`recovery._audit`, each appending `{"at", "event", "iteration", **details}`
under the task lock, and saved by `_save` or, in the interface's operations
and in a waiting supervisor, by `save_json`: the atomic write of
`state.json`. A detail could replace `at`, `event` or `iteration`. Events had
no ID; `review_completed` carried the verdict and, when it was settled,
`reported`; `code_approved` named its review record. The readers
(`report.py`, the task timeline, the last three events of the task list,
`tools/`) read `at`, `event`, `iteration` and named details, and the engine
never read the history. The activity journal, the ledger and the findings
already had IDs of their own. The change extends `_event` instead of adding
an event bus, a database or a second journal.

**Changes.** Every event written has `version`, `id` (`WE-0001`), `task_id`
and `phase` beside the fields it had, set by `history.append` and never by a
detail; text is cut and redacted, lists and objects bounded. A new number is
past every ID of the history and past its length. `review_completed` names
its ledger record, counts the issues and the issues recorded under no
finding, lists the findings recorded, new and linked, and gives
`normalized` when the backend settled the verdict. `code_approved`, or
`task_completed` when the same run completes the task, names the findings
the approval made `PENDING_VERIFICATION`. `evidence_invalidated` and
`evidence_ledger_restarted` name the records they wrote. Older events are
never rewritten. `docs/ARCHITECTURE.md`, section 15, has the schema and the
limits of crash consistency.

**Where this differs from the request, and why.**

- Field names follow the records of the repository: `version`, as the
  `acceptance` and `findings` records, the ledger and the environment check
  have it, and `id` for the event's own identity, as records, findings and
  criteria have it. `task_id` is kept: a reference, as `finding_id` and
  `criterion_id` are. The ledger record of a review is `evidence`, the name
  `code_approved`, `evidence_recorded` and `authorization_decided` already
  used, not `review_evidence_id`.
- IDs have at least four digits (`WE-0012`), as ledger records (`E-0012`);
  a number past 9999 keeps all its digits.
- Scenario D asked for a review that "creates RF-001 and recognizes
  RF-002". A new finding is numbered past every ID in use, so RF-002 cannot
  exist before RF-001. The test has a second review recognize RF-002 by its
  ID and create RF-003, and a third recognize RF-001 by the same words.
- `code_approved` is still written only when the task does not complete at
  once: writing it there too would change the events of the loop. When the
  run that approves the code completes the task, `pending_verification` is
  on `task_completed`.
- A detail named like a field raises `ValueError` instead of being dropped:
  it is a mistake of the code that calls `_event`, and the tests exercise
  every call.
- `phase` is the phase at the moment the event is recorded: `task_completed`
  has `complete`, and the `evidence_invalidated` that follows a development
  step has `test`, as `state.json` has at that moment.

**Tests.** `tests/test_history.py`, 15 tests: the schema and the next ID, a
detail that names a field (through `history.append`, `core._event` and
`recovery._audit`), the bounds and the redaction, the numbering past older
events, past an ID beyond the length and past values that are not IDs; and,
with scripted providers, a run whose every event is numbered and saved (A,
B), an older history run on (C), a review with new and linked findings and a
settled verdict, and issues recorded under no finding (D), findings left out
and made to wait by an approval, with no event saying `RESOLVED` (E), the
three pauses a Resume leaves unchanged byte for byte and a Resume that has
something to do (F), an interruption, a process that ends after the review
record and before the checkpoint, and quota recovery (G), a review record
invalidated and then a ledger started again, and the activity journal and
events added to the history by hand verifying nothing (H). Run on native
Windows with Python 3.13.3 against the `core.py` and `recovery.py` of
`bd6536b`, with the new module present so that it imports, 12 of the 15
failed (10 failures, subtests counted, and 5 errors); the three that passed
test the new module alone (two) or a property that already held (H). Each of
the seven new protections was run alone on native Windows before the full
set and detected. The decisions of the scenario recorded before findings
(`DECIDED`) are unchanged.

Validation on October 17, 2026, of these changes. In WSL2, `~/.local/bin`
and `/usr/local/bin` were removed from `PATH`; on native Windows,
`.local\bin`, the WinGet links and the folders of the VS Code extension.
`shutil.which` found neither `claude` nor `codex` in either, and no new file
appeared under `~/.claude/projects` or `~/.codex/sessions` after the WSL2
runs:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_history`, `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery`, `test_recovery_checks`, `test_cli`, `test_ui`, `test_frontend`, `test_integration_cli`, `test_environment`, `test_agents`, `test_live_activity`, `test_storage`, `test_provider_e2e`, `test_reliability_e2e` | Native Windows, the system Python 3.13.3: 438 tests, 434 passed, 4 skipped, 470 s | 0 |
| Unittest modules `test_history`, `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery`, `test_recovery_checks` | Native Windows, Python 3.11.3: 207 tests, 206 passed, 1 skipped, 208 s | 0 |
| Protections | WSL2, Python 3.12.3: 213 of 213 removed safeguards detected, 0 missed (seven of them new), 435 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.07 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, 130 s | 0 |
| Publication scanner | 122 files checked; the same five findings as in the next section | 1 |

The scanner is not a clean pass: its five findings are those recorded
before. Every provider was scripted: no model was called. Under the rule of
October 17, 2026, the full unittest matrix, the package build and `twine
check` were not run here. The opt-in tests in the real Codex sandbox were
not run: the environment check did not change. `tests/test_browser_tools.py`
was not run: `tools/ui_e2e.py` did not change.

**Not verified.** The events do not depend on a provider, and none was
called. What the sections below say under "Not verified" about the fields of
the review schema holds here too: whether Claude Code and Codex give finding
IDs back as asked decides how many findings `linked_findings` lists.

## Findings with a criterion the task does not have, and IDs kept from the findings field only (October 17, 2026)

This section covers changes on top of `40c5e5c`, which holds the findings of
the next section: `findings.py`, the docstring of `core._findings`,
`tests/test_findings.py` and nine new mutation protections. The package
version is unchanged, 0.2.1.

**The review of `40c5e5c`.** It found two problems, both reproduced against
the sources of `40c5e5c`:

- **A criterion the task does not have was taken for none.** `_identity`
  turned such a `criterion_id` into `None`, the value of an issue about no
  criterion. In a task with `AC-01` only, an issue naming `AC-999` with
  `finding_id` `RF-001`, a finding about no criterion with the same kind and
  file, was linked to it (`explicit`).
- **Free text could use up the numbers.** `findings.named` took anything
  shaped like a finding ID anywhere in a ledger. A `manual` record whose
  summary quoted `RF-999999` moved `next` past the last number, and no new
  finding got an ID afterwards.

**Changes.**

- `_criterion` tells a criterion of the task, none (missing, null or empty)
  and any other value apart. An issue with another value is linked to
  nothing: a claim is refused ("the issue names a criterion this task does
  not have"), and the rule of identical words passes it over. The finding it
  becomes keeps the value, shortened, in a new field `unknown_criterion`,
  and is never linked either: a claim for it is refused, the rule of
  identical words passes it over, and `observe` records no issue under it.
  The reviewer is shown such a finding with "(not a criterion of this task)"
  and told that an issue naming a criterion the task does not have is
  recorded as a new problem.
- A finding saved before `unknown_criterion` existed, without a criterion,
  may have come from such an issue: both were saved the same way. `load`
  reads it with `unknown_criterion` `""`, which is saved back as such, so it
  is never linked and its history stays as it is (a claim is refused: "that
  finding was saved before a criterion the task does not have was kept").
  One saved with a criterion of the task is unaffected. `load` refuses an
  `unknown_criterion` that is not text, or one beside a `criterion_id`.
- `findings.named` reads only the `findings` field of each record, in the
  text of each line and up to where its list or the line ends, so a review
  record cut short by a crash, or damaged, still keeps the IDs it shows. The
  active ledger and each ledger put aside are read as before. Inside a JSON
  string `json.dumps` always writes a quote as `\"`, so other text cannot
  pass for that field, not even text that writes its key out.

**Where this goes beyond the request, and why.** The request named the
issue's side: refuse a link when the issue names a criterion that is not
valid. Linking an issue about no criterion to a finding that came from such
an issue is the same confusion the other way round, so that finding is never
linked either. The rule for findings saved before follows the one for files
saved shortened: a value that cannot be told apart is not presumed to match.

**Tests.** In `tests/test_findings.py`, two new tests:
`test_a_criterion_the_task_does_not_have_is_not_taken_for_none` (claims and
identical words refused both ways, a value padded with spaces, one that is
not text, an empty one that names none, the prompt, and `observe` refusing
crafted links) and
`test_a_finding_saved_without_a_criterion_before_unknown_ones_were_kept_is_never_linked`.
`test_an_id_is_never_given_twice` now expects the IDs of the `findings`
fields only: a summary quoting `RF-009`, `RF-999999` and the key of the
field with `RF-999998`, a note and a line typed by hand take no number,
while a review record cut short at the end of the active ledger and one in
a ledger put aside keep theirs, and `core._findings` reserves up to
`RF-021`. The test of what `load` refuses has two more cases. Run on native
Windows with Python 3.13.3 against the sources of `40c5e5c`, with the new
tests, they failed with four failures and one error, each for the reason
expected: the issue naming `AC-999` was linked to `RF-001` (`explicit`);
`named` also returned `RF-009` and `RF-999995` to `RF-999999`; the two new
`load` cases were read; the test of a finding saved before stops with a
`KeyError`, since that version saved no `unknown_criterion`. Each of the
nine new protections was run alone on native Windows and detected. The
decisions of the scenario recorded before findings (`DECIDED`) are
unchanged.

Validation on October 17, 2026, of these changes. In WSL2, `~/.local/bin`
and `/usr/local/bin` were removed from `PATH`; on native Windows,
`.local\bin` and the WinGet links. `shutil.which` found neither `claude` nor
`codex` in either, and no new file appeared under `~/.claude/projects` or
`~/.codex/sessions` after the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery_checks` | Native Windows, the system Python 3.13.3: 127 tests passed, 104 s | 0 |
| The same modules | Native Windows, Python 3.11.3: 127 tests passed, 119 s | 0 |
| Protections | WSL2, Python 3.12.3: 206 of 206 removed safeguards detected, 0 missed (nine of them new), 400 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, 125 s | 0 |
| Publication scanner | 120 files checked; the same five findings as in the next section | 1 |

Every provider was scripted: no model was called. Under the rule of October
17, 2026, the full unittest matrix, the package build and `twine check` were
not run here. The opt-in tests in the real Codex sandbox were not run: the
environment check did not change. What the next section says under "Not
verified" holds for this change too.

## Findings of a review keep their identity (October 17, 2026)

This section covers changes on top of `d010809`: the new module
`findings.py`, the review stage, `_record_review` and the reviewer's prompt in
`core.py`, two fields of the review schema in `acceptance.py`,
`tests/test_findings.py` and fourteen new mutation protections. The package
version is unchanged, 0.2.1. The request was the second step of the user's
plan for 0.3, "Structured Review Findings".

**What existed.** The issues of a review were kept in `state["review"]` until
the next review replaced them, in `feedback.md` and in each iteration's
`reviewer.reply.md`; the `review` record of the ledger counted them
(`issues`). Nothing tied an issue to one an earlier review had reported. The
findings extend that path (`parse_review`, `settle_review`, `_record_review`)
instead of adding a second review system, and live beside the `acceptance`
record in `state.json`, so that a version without them keeps the key when it
saves the state.

**Changes.** Each issue of a validated review becomes a finding with an ID
(`RF-001`), or is linked to an earlier one by an explicit `finding_id` whose
kind, file and criterion match, or by identical words when exactly one
finding matches. The record, the rules and what is refused are described in
`docs/ARCHITECTURE.md`, section 14, "Findings of the reviews". The reviewer
is shown the findings; the schema gives each issue `finding_id` and
`criterion_id`; the ledger's `review` record names the findings of its
issues.

**Where this differs from the request, and why.**

- `evidence_refs` is `reported_in`: the records it names prove that a review
  reported the problem, not that it exists or is gone.
- `owner` has a fifth value, `nobody`, for an observation, which asks for
  nothing of anybody (`unknown` would say that someone has to act).
- No finding becomes `RESOLVED`. Every confirmation available is a
  reviewer's judgement, and an approval is about the code as a whole. A
  review that approves the code makes the developer's findings it did not
  report `PENDING_VERIFICATION`, naming that review, as the request allows.
- `criterion_id` was added to the issues of the schema as well as
  `finding_id`: the link of a finding to a criterion needs a source, and the
  check of an explicit link compares it.
- A second deterministic rule links an issue without an ID that repeats a
  finding word for word, spaces and case aside, when exactly one finding has
  its kind, file, criterion and words. Without it, a reviewer that ignores
  the IDs would make a new finding at every iteration for the same report.

**Tests.** `tests/test_findings.py`, 21 tests: the rules (new problem, the
reviewer setting nothing, the fixed rules for owner and flags, explicit links
through new words and other lines, each refused claim, identical words, a
finding left out, an ID never given twice, a review recorded once, what
`load` refuses, the prompt, the schema, a record that cannot be read) and
the engine scenarios A to G of the request. F has two scenarios: a run
interrupted after its review was recorded and resumed at the same
checkpoint, and a process that ends after the review record is written and
before the state is saved, after which the ID written to the ledger is not
given again. The decisions of the G scenario (events, status, phase,
iteration, pause, verdicts, approval and criteria) were recorded by a script
that uses only helpers of `tests/test_acceptance.py`, run against the
sources of `d010809`, and are equal, the time of the pause aside, with these
changes. Against the sources of `d010809` the new module fails to import
(one error): there was no `findings` module. Each of the fourteen new
protections was run alone, on native Windows, before the full set, and
detected. One reason was changed after that run: a claim of an ID with
another file named first that another issue had taken it; it now names the
file. The full set ran after that change.

Validation on October 17, 2026, of these changes before the review below.
In WSL2, `~/.local/bin` and `/usr/local/bin` were removed from `PATH`; on
native Windows,
`.local\bin`, the WinGet links and the folders of the VS Code extension were
removed from `PATH` for reliability and the browser check. `shutil.which`
found neither `claude` nor `codex` in either, and no new file appeared under
`~/.claude/projects` or `~/.codex/sessions` after the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery_checks`, `test_agents`, `test_live_activity`, `test_ui`, `test_cli`, `test_frontend`, `test_integration_cli`, `test_environment`, `test_recovery` | Native Windows, Python 3.13.3 (the interpreter of `.build-venv`): 389 tests, 387 passed, 2 skipped, 258.523 s | 0 |
| Unittest modules `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery_checks` | Native Windows, Python 3.11.3: 120 tests passed, 102.326 s | 0 |
| Unittest module `test_findings` | Native Windows, the system Python 3.13.3: 21 tests passed | 0 |
| Protections | WSL2, Python 3.12.3: 186 of 186 removed safeguards detected, 0 missed (fourteen of them new), 377 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.04 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, 127 s | 0 |
| Publication scanner | 120 files checked; five findings: `debug.log`, the three existing binary mascot assets, and `.claude`, an ignored folder whose `settings.local.json` sets a Claude Code environment variable and was written on October 17, 2026 outside these changes | 1 |

The scanner is not a clean pass: `debug.log` and the images are the findings
recorded before, and `.claude` is private local state that Git ignores.
Every provider was scripted: no model was called. Under the rule of October
17, 2026, the full unittest matrix, the package build and `twine check` were
not run here. The opt-in tests in the real Codex sandbox were not run: the
environment check did not change. `tests/test_browser_tools.py` was not run:
`tools/ui_e2e.py` did not change.

**Not verified.** The fields `finding_id` and `criterion_id` of the schema,
and the list of findings in the prompt, had not been tried with an
authenticated CLI: whether Claude Code and Codex fill them as asked is not
known. A reviewer that describes a problem again in other words and gives no
ID makes a new finding.

**A review of these changes.** It found three problems, each reproduced:

- **Links checked on shortened copies.** `_file` and `_description` cut the
  file to 300 characters and the description to 600, and those copies were
  compared. `clip` keeps the first characters and adds how many it cut off,
  so two different values with the same beginning and the same length became
  the same text: two different descriptions of 712 characters were recorded
  under RF-001 (`identical`), and an explicit link was accepted for a finding
  whose file, of 311 characters, was another one.
- **An ID given again after the ledger was started again.** `findings.named`
  read only the active ledger. After a process ended once the review record
  naming RF-001 was written and before the state was saved, and the ledger
  was then found damaged, the run put it aside, started a new one, and gave
  RF-001 to another problem.
- **What `blocking` meant.** It was `acceptance.requires_change`, what keeps
  the code from being approved, where the request defines it as whether a
  correction or a check is needed before the task can be done. A
  `MANUAL_ACTION_REQUIRED` finding about a required criterion waiting for a
  person (`AWAITING_MANUAL_VALIDATION`), owner `user`, had `blocking` false.

**Changes.**

- The file and the words are compared whole, through the SHA-256 of their
  normalized text, saved as `path_key` and `words_key`. `path` and
  `description` stay the shortened copies they were, kept to be shown and no
  longer compared. A finding saved without the keys gets them from those
  copies only where `clip` cut nothing off (a copy no longer than its limit);
  otherwise the key is null, the finding is never linked through it, an ID
  claimed for it is refused ("the file of that finding was saved shortened:
  it cannot be compared"), and its history is left as it is.
- `findings.named` takes the task's folder and searches, as text and line by
  line, the active ledger and every ledger `evidence.restart` put aside
  (`evidence.ARCHIVED`, now also what `restart` counts), for anything shaped
  like a finding ID. Those files are only read, and nothing read there counts
  as evidence: the restarted ledger still proves nothing. `Findings.reserve`
  moves `next` past them, and `core._findings` does it under the task lock
  before each review. A ledger that cannot be read leaves that review without
  findings (`findings_not_recorded`), since which IDs are taken would not be
  known. No number past 999999 is given.
- `blocking` holds for a change the code needs (`requires_change`), and for a
  `VALIDATION_REQUIRED`, `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED` or
  `MANUAL_ACTION_REQUIRED` issue about a required criterion that is not
  verified when the issue is reported. Never for an observation, an optional
  criterion or no criterion. It describes; nothing reads it to decide. A
  finding saved before keeps its value until it is reported again.

**Tests of the review.** In `tests/test_findings.py`, five new tests:
`test_identity_is_compared_in_full_and_not_on_the_shortened_text_that_is_kept`,
`test_a_finding_saved_with_shortened_text_is_never_taken_for_a_match`,
`test_blocking_says_whether_a_correction_or_a_check_is_needed_before_the_task_can_be_done`
(13 cases: changes to the code, required checks, an optional criterion, a
verified one, no criterion, observations, a value the reviewer gave),
`test_a_crash_and_a_ledger_started_again_never_give_an_id_twice` (the ledger
put aside is unchanged, and every record that counts for a criterion is of
the new ledger) and `test_a_check_that_a_required_criterion_waits_for_is_blocking`
(the case of the review, through the engine, which pauses at `validate` as
before). `test_an_id_is_never_given_twice` also covers a ledger put aside, one
that cannot be read and the last number, and the test of what `load` refuses
covers two malformed keys. One test changed:
`test_owner_actionable_and_blocking_follow_the_kind_and_the_plan` became
`test_owner_and_actionable_follow_the_kind_and_the_plan`; `blocking` has its
own test now, and three of its cases, `VALIDATION_REQUIRED` about a required
criterion that is not verified, expected false where the corrected
definition gives true. Run on native Windows with Python 3.13.3 against the
code before the correction, the new tests failed with nine failures, each for
the reason expected: the long description linked as `identical`, the
shortened record accepting an `explicit` link, RF-001 given again after the
restart, and `blocking` false in five required cases and in the engine
scenario. The path collision, which that test reaches after the description,
was confirmed apart: a claim for another file of 311 characters was linked
(`RF-001`, `explicit`). The 21 tests from before passed on that code. After
the correction each of the 25 protections of `test_findings`, twelve of them
new and two changed, was run alone and detected.

Validation on October 17, 2026, of that correction, with `PATH` filtered as
above (`shutil.which` found neither CLI) and no new file under
`~/.claude/projects` or `~/.codex/sessions` after the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| The thirteen unittest modules of the first table | Native Windows, the system Python 3.13.3: 394 tests, 392 passed, 2 skipped (an interrupt of a detached run and a change of the process time zone need POSIX), 256.825 s | 0 |
| Unittest modules `test_findings`, `test_acceptance`, `test_criteria_ui`, `test_workflow`, `test_recovery_checks` | Native Windows, Python 3.11.3: 125 tests passed, 117.618 s | 0 |
| Protections | WSL2, Python 3.12.3: 197 of 197 removed safeguards detected, 0 missed (twelve of them new), 413 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, 128 s | 0 |
| Publication scanner, after the documentation of this review | 120 files checked; the same five findings | 1 |

What the paragraph after the first table says about the scanner, the
scripted providers, the CI checks, the real Codex sandbox and
`tests/test_browser_tools.py` holds for this run too, and so does "Not
verified".

## Saved criteria that cannot be read pause the task, and statuses shown as the ledger has them (October 17, 2026)

This section covers changes on top of `d04ec84`, the commit that holds the
change of the next section: `acceptance.py`, `evidence.py`, `core.py`,
`app.py`, `cli.py`, `report.py` and `static/js/tasks.js`, with their tests,
sixteen new mutation protections (and one removed) and two corrections of
`tools/ui_e2e.py`. The package version is unchanged, 0.2.1. Commit
`e7c8243` holds them up to the review of the ledger reference; the further
review at the end of this section is about `e7c8243`.

**The review of `d04ec84`.** It found two problems:

- Keeping a copy protects the data, not the requirements in force. A record
  written by a later version may hold required criteria that `task.md` does
  not list, and `task.md` never holds what an author set beyond the text
  (`required`, kinds, dependencies), so the rebuilt record could ask for
  less. Run against the sources of `d04ec84`, the new test shows it: the
  record was replaced, and the reviewer was called again.
- `load` checks the shape of evidence references, not that the ledger still
  holds them and counts them, and the task page, the list of tasks and
  `patchrondo criteria` showed the statuses as saved. With the user's check
  for a criterion invalidated in the ledger after the last save, the sources
  of `d04ec84` showed that criterion `VERIFIED` and the task `RELEASE_READY`,
  on the page and on the command line.

**Changes.**

- A record that `load` refuses is never replaced, and no copy of it is kept
  any more: `core._keep_unread` is gone. The run pauses with
  `acceptance_unreadable` (source `acceptance`) before any agent, environment
  check or project command; the record and the ledger stay byte for byte as
  they were, and `report.md` says nothing about criteria it cannot read.
  While the record still cannot be read, a Resume returns the saved state
  (no event, no check, no call), and checking, attaching evidence and
  deciding about a criterion are refused. Only a task with no record at all
  is planned from `task.md`, as before. The page names the pause.
- What shows criteria outside a run judges a copy of the record in memory
  against the ledger as it is (`acceptance.judged_now`, `refresh` on a copy)
  and writes nothing. A saved `VERIFIED` the ledger does not confirm is shown
  with the status the ledger gives, and a reason that says it was saved as
  verified. What was saved is kept apart: `saved_status` for each criterion
  and `saved` for the task in the interface, "(saved as …)" on the command
  line. The list of tasks keeps the result while `state.json` and the ledger
  keep their signatures; judging the 75 tasks of a home of the browser check
  without that cache took 14 ms on native Windows. `app.ACCEPTANCE_FIELDS`,
  no longer used, was removed.

**Tests.** In `tests/test_acceptance.py`,
`test_a_record_that_cannot_be_read_pauses_the_task_and_nothing_replaces_it`
replaces `test_a_record_that_cannot_be_read_is_kept_aside_and_rebuilt_with_nothing_verified`
(an edited record, and one of schema version 2 with a criterion only it
knows: the pause, the record and the ledger unchanged, the report, the
Resume, the refused actions, and the task going on once the record is put
back), and
`test_what_shows_the_criteria_judges_them_against_the_ledger_as_it_is_now`
covers the view and the command line. In `tests/test_criteria_ui.py`,
`test_what_is_shown_is_judged_against_the_ledger_as_it_is_now` covers the task
page and the list of tasks, and one expectation changed:
`test_a_ledger_that_was_edited_is_reported_and_reading_it_changes_nothing`
expected the saved `VERIFIED` "as last judged" beside the problem, and now
expects `PENDING` with `saved_status` `VERIFIED` and the approval of the code
withdrawn in the view. Run on native Windows with Python 3.13.3 against the
sources of `d04ec84`, and again against those of `d4c0ecd`, the pause test
failed in both of its subtests (the task paused with `awaiting_validation`
after a reviewer call) and the three tests of what is shown failed. Each of
the five new protections was run alone before the full set and detected.

**Two races of the browser check, corrected.** In its `criteria` scenario, two
of three full runs of `tools/ui_e2e.py` failed before these corrections, at
different steps, and the third passed every check. Once the form created the
task in the project of the previous scenario: it takes the project named in
its address only once the page knows that project, and the scenario opened it
right after registering the project through the API. The other time the
button of the last check was disabled when the tool pressed it: the task's
lock, held by `attach_evidence` for the check just before, had reached the
page, its release had not yet. The first of these failures happened on the
code of `d04ec84`, before `app.py` had changed. The scenario now waits until
the page shows the new project before it opens the form, and every press
waits for its button to be enabled, as a person has to.

Validation on October 17, 2026, of these changes before the review below.
In WSL2, `~/.local/bin` and `/usr/local/bin` were removed from `PATH`, and
`shutil.which` found neither `claude` nor `codex`:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_acceptance`, `test_criteria_ui`, `test_cli`, `test_ui`, `test_frontend`, `test_workflow`, `test_integration_cli` | Native Windows, Python 3.13.3: 166 tests, 165 passed, 1 skipped, 116.621 s | 0 |
| `tests/test_browser_tools.py`, after the last change to `tools/ui_e2e.py` | Native Windows, Python 3.11.3: 5 tests passed | 0 |
| Protections | WSL2, Python 3.12.3: 161 of 161 removed safeguards detected, 0 missed (five of them new) | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios, three runs after the last change | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed, in each run | 0, 0, 0 |
| Publication scanner | 118 files checked; four findings: `debug.log` and the three existing binary mascot assets | 1 |

The scanner is not a clean pass: `debug.log` is an ignored one-line message
of Chrome's crash reporter from October 8, 2026, and the images need manual
review as before. Every provider was scripted: no model was called. Under the
rule of October 17, 2026 (changelog, "Validation responsibilities"), the full
unittest matrix, the package build and `twine check` were not run here. The
opt-in tests in the real Codex sandbox were not run: the environment check
did not change.

**A review of these changes.** What shows criteria judged the ledger as it
reads, without comparing it with the records the saved record had been
judged from (`Ledger.anchored` against its `ledger` count and head). On
these changes before the correction: once an invalidation of the user's
check had been judged and saved, removing the last line of the ledger left
three records that fit together, and the criterion went from
`AWAITING_MANUAL_VALIDATION` to `VERIFIED` and the task from
`AWAITING_VALIDATION` to `RELEASE_READY` on the page, in the list of tasks
and on the command line, beside the warning that the ledger no longer held
what the state had seen. Changing that line instead of removing it gave the
same result: an invalidation that no longer fits the chain is not applied.

- `evidence.Ledger.for_state` gives, for a ledger that no longer holds those
  records unchanged, a copy in which no record is trusted, with the problem
  named (`evidence.UNANCHORED`), and the ledger itself otherwise.
  `judged_now` and `view` judge from that copy, so the statuses, the
  results, the counts and the records listed are those the next run, which
  starts the ledger again, will find. The file is not touched.
- `app._criteria` no longer adds the problem itself: the view carries it.
  `patchrondo criteria` prints it, and `core._ledger` uses the same text.

**Tests of the review.** In `tests/test_acceptance.py`,
`test_a_ledger_that_lost_what_the_state_saw_confirms_nothing_where_criteria_are_shown`
removes the last record in one subtest and changes it in the other, and
covers the view, the command line, that reading writes nothing, and that
the next check agrees and keeps the file aside unchanged. In
`tests/test_criteria_ui.py`,
`test_a_ledger_cut_short_after_the_last_save_confirms_nothing_on_the_page_or_in_the_list`
covers the task page and the list of tasks, and one expectation changed:
`test_a_ledger_that_was_edited_is_reported_and_reading_it_changes_nothing`
expected `E-0001`, the record before the changed one, trusted and counting;
the state had seen the changed record, so no record counts now. Run on
native Windows with Python 3.13.3 before the correction, both subtests and
the page test failed. Each of the four new protections was run alone before
the full set and detected.

Validation on October 17, 2026, of that correction, with `PATH` in WSL2
filtered as above (`shutil.which` found neither CLI) and no new file under
`~/.claude/projects` or `~/.codex/sessions` after the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_acceptance`, `test_criteria_ui`, `test_cli`, `test_ui`, `test_frontend`, `test_workflow`, `test_integration_cli`, `test_recovery_checks` | Native Windows, Python 3.13.3: 170 tests, 169 passed, 1 skipped (an interrupt of a detached run needs POSIX), 157.244 s | 0 |
| Unittest modules `test_acceptance`, `test_criteria_ui`, `test_cli` | Native Windows, Python 3.11.3: 76 tests passed, 77.429 s | 0 |
| Protections | WSL2, Python 3.12.3: 165 of 165 removed safeguards detected, 0 missed (four of them new), 346 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed | 0 |
| Publication scanner | 118 files checked; the same four findings | 1 |

`tools/ui_e2e.py` did not change after the table above, so
`tests/test_browser_tools.py` was not run again. What the paragraph after
the first table says about the scanner, the scripted providers, the CI
checks and the real Codex sandbox holds for this run too.

**A further review of `e7c8243`: what `load` accepted.** It found two
problems in `Acceptance.load`:

- `"acceptance": null` was read as no record, like a state without the key,
  so a run would plan the criteria from `task.md` again and lose what only
  the record held. Run against the sources of `e7c8243`, with the record of
  a task waiting at `validate` set to null, a run rebuilt the record, called
  the reviewer and paused with `awaiting_validation`.
- The fields of a criterion were checked for their type only, and the
  block's approval of the code, outcome and capabilities fell back to
  defaults. With `review` saved as `{"outcome": []}`, the same run on
  `e7c8243` stopped
  with `TypeError: unhashable type: 'list'` when the criterion was planned.
  Of the 28 changed fields of the new unit test, `e7c8243` accepted all 28,
  keeping them as saved or putting a default in their place.

**Changes.** Only a state without the key is a task from before criteria
were tracked: a null is refused (`The acceptance record of the task is
null`) and the task pauses with `acceptance_unreadable`, as for any record
`load` cannot read. `Criterion.from_dict` checks what a criterion's
`review`, `authorization`, `classification`, `requires` and `toolchains`
hold, and its executor and verifier, against the values this version
saves; `load` does the same for `code`, `ledger`, `capabilities` (the shape
`capabilities.detect` gives them), `outcome`, `source` and the dates. A
field the record lacks still takes its default; one it holds is read as
saved or the record is refused, naming the field. `report.md` says that the
saved criteria cannot be read for every record `load` refuses, a null
included; it said nothing before for a record that was not an object with
a list of criteria.

**Tests of this review.** In `tests/test_acceptance.py`,
`test_a_saved_record_that_is_not_one_is_refused` now loads a record whose
nested fields have the shapes this version saves, refuses a null and each
of the 28 changed fields, and
`test_a_record_that_cannot_be_read_pauses_the_task_and_nothing_replaces_it`
has two more subtests, the null and the review outcome, through the pause,
the unchanged record and ledger, the report, the Resume, the refused
actions and the task going on once the record is put back. Run on native
Windows with Python 3.13.3 against the sources of `e7c8243`, the unit test
failed and both new subtests failed, one with the `TypeError`. Each of the seven new protections was run alone
before the full set and detected.

Validation on October 17, 2026, on the final code, with `PATH` in WSL2
filtered as above (`shutil.which` found neither CLI) and no new file under
`~/.claude/projects` or `~/.codex/sessions` after the WSL2 runs:

| Check | Platform and result | Exit status |
|---|---|---|
| Unittest modules `test_acceptance`, `test_criteria_ui`, `test_cli`, `test_ui`, `test_frontend`, `test_workflow`, `test_integration_cli`, `test_recovery_checks`, `test_agents`, `test_environment`, `test_live_activity`, `test_recovery` | Native Windows, Python 3.13.3: 368 tests, 366 passed, 2 skipped (an interrupt of a detached run and a change of the process time zone need POSIX), 325.356 s | 0 |
| Unittest modules `test_acceptance`, `test_criteria_ui`, `test_cli` | Native Windows, Python 3.11.3: 76 tests passed, 78.021 s | 0 |
| Protections | WSL2, Python 3.12.3: 172 of 172 removed safeguards detected, 0 missed (seven of them new), 376 s | 0 |
| Reliability, `--repeat 3` | Native Windows: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Reliability, `--repeat 3` | WSL2: 42 passed, 0 failed, 0 skipped | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Browser, all twelve scenarios, one run | Native Windows, Python 3.13.3, Chrome 155.0.8059.82 headless: 353 passed, 0 failed | 0 |
| Publication scanner, after the documentation of this review | 118 files checked; the same four findings | 1 |

What the paragraph after the first table says about the scanner, the
scripted providers, the CI checks and the real Codex sandbox holds for this
run too.

---

[Next · Criteria records kept when they cannot be read (October 16, 2026)](2026-10-criteria.md)
