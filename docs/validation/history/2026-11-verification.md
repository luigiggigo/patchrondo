[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## Verification Center and evidence bundles (November 5, 2026)

This section covers a working tree on top of `73858c1`: the new modules
`bundle.py` and `static/js/views/verification.js`; `evidence.parse` (the
check of `evidence.read`, now on given bytes); the read model and export
operations in `app.py`; the `/verification…` routes and the download in
`ui.py`; `patchrondo bundle export|verify` in `cli.py`; the Verification tab
in `static/js/views/task.js`, wording in `static/js/tasks.js`, `download` in
`static/js/api.js`, styles in `views.css`; `tests/test_bundle.py` (29 tests),
`tests/test_verification_center.py` (6); the `verification` scenario of
`tools/ui_e2e.py` and the new tab in `quality`; eighteen mutation protections;
ARCHITECTURE section 19, USAGE, DESIGN, TESTING, SECURITY, ROADMAP, README and
the changelog. No decision of the loop changed: no engine module other than
`evidence.py` (a pure split of `read`) was edited, and `gate.py`,
`provenance.py`, `acceptance.py` and `core.py` are unchanged. The package
version is unchanged, 0.2.1.

**Asked for.** The user's "0.35 Phase 2 / Step 4": a Verification Center in
the dashboard that explains the gate, the criteria and the evidence and
offers only actions the backend supports, and an exporter of portable,
checkable evidence bundles, with a verifier; no new acceptance rule, no
bypass of the gate, no commit or push.

**Audit.** Remote `main` was `73858c1` at the start, equal to the local HEAD,
with a clean working tree; run 41923687095 for it had succeeded, and there
were no tags or Releases (checked on November 5, 2026). The two conditions
left open by Step 3 were checked against the code and its tests, not
changed: an open blocking finding cannot coexist with a `PASS` that nothing
settles, and an approval of an earlier snapshot is not reused after the
files change (`tests/test_gate.py`, `WorkflowTests`, lines 423–600, passed
with Python 3.13 and 3.11 below). No defect allowing a false completion was
found. The dashboard already carried the saved gate in `state.json`, the
criteria judged now and the last 200 records with their validity in the
task detail; what was missing was the gate's conditions in words, a paged
view of a large ledger, record provenance, and an export.

**Decisions.**

- The page shows the gate as the engine saved it, with `gate_state` saying
  whether it is about the ledger as it is now; it never evaluates a gate
  (that needs the worktree's fingerprint, which only a run or *Check again*
  takes under the lock). A `PASS` saved before newer evidence is shown amber
  as *Not current*, with *Evaluate again*.
- Actions come from the backend (`_verification_actions`), each mapped to an
  existing path; *Complete* only for a saved `COMPLETE` at `validate`.
- An export takes no lock: it reads both files twice and refuses when they
  differ four times. Holding the task lock would have stopped runs during an
  export; a coherent pair of readings is enough because both files are
  written whole (`save_json` replaces; ledger lines are appended whole).
- The ledger is copied byte for byte, so the verifier can check the hash
  chain again; the state's text is masked. Detailed bundles hold only what
  records name, from the task's `runs` folder.
- The CLI uses `bundle` rather than `evidence verify`: `evidence` already
  records a check by the user.
- On native Windows `zipfile` turns a backslash in an entry name into a
  slash when it reads an archive; a first version of the verifier read
  `a\b.txt` as an unexpected `a/b.txt` (`MODIFIED`) on Windows and as an
  unsafe name on POSIX. It now checks the name as stored (`orig_filename`).
  Found by the first run of the new tests.

**Checks run** (November 5, 2026; native Windows 11 Pro 10.0.26300, Python
3.13.3 and 3.11.3, Git 2.50.1; WSL2 Ubuntu, Python 3.12.3, Git 2.43.0;
scripted or synthetic providers only, no real provider call):

| Check | Platform | Result |
|---|---|---|
| Baseline before any edit: `test_gate.py`, `test_criteria_ui.py`, `test_frontend.py` | Windows, 3.13.3 | 34, 10 and 6 passed, exit 0 |
| `py_compile` of every changed Python file | Windows, 3.11.3 | exit 0 |
| 15 focused modules (`test_bundle`, `test_verification_center`, `test_frontend`, `test_ui`, `test_criteria_ui`, `test_gate`, `test_cli`, `test_browser_tools`, `test_recovery_checks`, `test_run_tests`, `test_provenance`, `test_acceptance`, `test_coherence`, `test_publication`, `test_verification`) | Windows, 3.13.3 and 3.11.3 | 350 tests each, all passed, exit 0; 6 skipped each (1 in `test_ui`, 1 in `test_provenance`, 4 in `test_verification`: tests of the other platform, and real pytest) |
| `test_bundle.py`, `test_verification_center.py` | WSL2, 3.12.3 | 29 and 6 passed, 0 skipped, exit 0 |
| `test_coherence.py` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Windows, 3.13.3 | 9 passed in 83 s, exit 0 |
| New mutations alone (scratch runner over `run_mutation`) | Windows, 3.13.3 | 18 of 18 detected, 86 s |
| `tools/recovery_checks.py protections --jobs 8` | WSL2, 3.12.3 | 320 of 320 removed protections detected, exit 0 |
| `tools/recovery_checks.py real-clock` | WSL2, 3.12.3 | 10/10 checks passed, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | WSL2, 3.12.3 | 42 passed, 0 failed, 0 skipped, exit 0 |
| `tools/reliability_e2e.py --repeat 3` | Windows, 3.13.3 | 30 passed, 0 failed, 12 skipped (crash and interrupt scenarios need POSIX signals), exit 0 |
| `tools/ui_e2e.py`, all 13 scenarios | Windows, 3.13.3, Chrome 156.0.8078.80 headless | 381 passed, 0 failed, exit 0 |
| `tools/check_publication.py` | Windows, 3.13.3 | exit 1, 6 findings, all pre-existing: `.claude/` and `debug.log` (ignored local files), four unchanged images for manual review |

The `verification` scenario's first run failed one check of 26 because the
driver's `press("Enter")` sends a key-down without its character, which does
not activate a focused button; the scenario now sends a full Enter through
the DevTools protocol, and passed 26 of 26 alone before the full run.

New regression coverage fails against the previous behavior: each of the
eighteen mutations removes one safeguard of this change from a copy of the
sources and the named tests fail. The `quality` expectation that ArrowRight
from *Overview* reaches *Criteria and checks* now expects *Verification*,
the tab inserted after *Overview*.

**Measurements** (Windows, 3.13.3, a ledger of 4,991 records, 3.0 MB, in
process, no HTTP): the Verification view 289 ms the first time and about
104 ms after (validity is cached; the criteria and overview are judged each
time); a page of 50 or 200 records 1–2 ms once the files settled (about
175 ms while they were less than two seconds old, which the cache does not
trust); one record 1 ms; a summary bundle 0.7 s, 311 KB compressed from
5.1 MB of files, 23.8 MiB peak traced memory; its verification 0.2 s. In the
browser scenario the page followed a check recorded from another session
within the usual event-stream delay.

**Not run, and why.** The full unittest matrix and package build and
`twine check` belong to CI and were not run locally; CI has not run on this
working tree. The opt-in real-sandbox tests concern the environment check,
which did not change. No real provider was called. The browser check runs on
native Windows only (no browser in WSL2), and in Chrome only.

**Limits.** Bundles are not signed: integrity, not authenticity. The page and
the bundle show what was saved and do not fingerprint the worktree. Masking
of detailed bundles is best effort. The view recomputes the criteria on each
request (about 0.1 s for 5,000 records here).
## The gate checks its own snapshot (November 4, 2026)

This section covers `268b82d` (on top of `a0bc8b5`) and one test added on
top of it: `gate.py` (`_elsewhere`,
`_worst`, the checks of the approval and of verified criteria in
`evaluate`), seven new tests in `tests/test_gate.py` (34 in all), two new
checks in `coherent` of `tests/test_coherence.py`, three new mutation
protections, ARCHITECTURE section 18 and the changelog. No engine module
other than `gate.py` changed; the package version is unchanged, 0.2.1.

**Asked for.** The user's "0.35 — Step 3 Hardening": verify, and correct only
where present, two possible P1 defects. (1) An open blocking finding must
keep a task from completion even without a criterion, after a later
approval, or with every test green; a finding is resolved only by
verifiable evidence, never by a claim or by being left out of a review. (2)
An approval must be bound to the snapshot it reviewed (HEAD, uncommitted and
untracked files) and never be reused for other files, after a Resume or a
crash included; green tests on new files do not renew an old review.

**Audit.**

- *Approval freshness.* `gitops.fingerprint` hashes HEAD, `git status` and
  every file Git does not ignore (tracked or not). `_record_review` binds the
  review to that fingerprint, taken by `_check_test_context` before and after
  the reviewer ran: files changed during the review pause with `stale_tests`
  and record nothing. `_sync(current=…)` invalidates every record about
  other files (`provenance.invalidate`; `evidence.outdated` with
  `PATCHRONDO_PROVENANCE=0`) and `Acceptance.refresh` turns an approval that
  stopped counting back to `PENDING`, so the review stage asks for a new
  review; `_complete` compares the files and the ledger again. No path of
  `run_task` reused an approval of other files. But `gate.evaluate` did not
  check it: a scratch script gave it a ledger with an approval and a passed
  command of fingerprint `A` and `snapshot="B"`, and it returned `PASS`. The
  gate relied on its caller. **Present in the gate, not reachable through
  the loop**: corrected in the gate.
- *Blocking findings.* `findings._about` sets `blocking` for a change the
  code needs (`requires_change`) or for a check of a required criterion that
  is not verified; nothing else. The first keeps the code from being
  approved: `parse_review` turns an approval naming such an issue into a
  request for changes, and an issue without a kind counts as one when high
  or critical. The second keeps the gate from `PASS` through the criterion,
  judged again from the ledger each time. A finding the reviewer sets a
  status or flag on keeps the backend's (`ANNOTATIONS` and fixed rules); the
  developer's handoff is not read. An approval moves the developer's
  findings it left out to `PENDING_VERIFICATION`, never `RESOLVED`.
  **Not present**: no reachable state has an open blocking finding that
  nothing settles beside a `PASS`. Deciding on findings directly would
  contradict ARCHITECTURE section 14 and, with no `RESOLVED` path, block
  every task that ever had a request for changes; not done.

**Decisions.**

- The gate uses the invalidation's own rule (`provenance.assess` with the
  fingerprint alone and artifacts taken as intact: the gate reads no file),
  so there is one definition of "about other files". `provenance.py` is
  unchanged, and so are its mutation patterns.
- An approval or a criterion's record about other files is
  `NEEDS_REVERIFICATION` with existing reasons
  (`APPROVAL_NO_LONGER_COUNTS`, `EVIDENCE_STALE`, `EVIDENCE_UNKNOWN` for a
  record without a fingerprint); no reason, decision, event or pause was
  added. An approval naming no approving review record is `ERROR`.
- No new finding status. `PENDING_VERIFICATION` is the "needs
  reverification" of the request; `DISMISSED` would need a user operation
  and an authorization, and nothing decides on findings for it to matter.

**Scenarios of the request and where they are checked** (G is
`tests/test_gate.py`, W `tests/test_workflow.py`, C `coherent`):

| # | Scenario | Test |
|---|---|---|
| 1, 3, 18 | open blocking finding without a criterion; "resolved" by the developer's handoff or by a status in the reviewer's issue; an approval that names it | G `test_an_open_blocking_finding_about_no_criterion_keeps_the_task_open_until_a_review_leaves_it_out` |
| 2, 5, 6 | a finding settled by evidence that counts; an observation that blocks nothing; evidence invalidated by a change | G `test_a_finding_that_asks_for_a_check_is_settled_only_by_evidence_about_the_files_of_now` |
| 4 | left out by a later review: not resolved | G (first test above); `test_findings` `test_a_finding_left_out_is_left_as_it_was_and_an_approval_only_makes_it_pending` |
| 4, 9, 18 | a blocking finding about no criterion, `PENDING_VERIFICATION`, then the files change: nothing completes until a reviewer shown it approves the new files; reported again, it reopens | G `test_a_blocking_finding_waiting_for_verification_completes_only_on_an_approval_of_the_files_of_now` |
| 7 | legacy finding, or a status beyond `OPEN` naming no record | G `test_a_finding_without_a_reliable_state_is_never_taken_as_resolved` |
| 8, 9, 10, 11, 12, 13, 15, 20 | no change: reused; untracked file, edit under the same HEAD, new commit, crash before the pause: new review after new tests, old one kept and not counting | G `test_an_approval_is_never_carried_over_to_files_that_changed_after_it` |
| 14 | files changed during the review | G `test_files_that_change_while_the_reviewer_reads_them_give_no_approval`; W `test_reviewer_changes_cannot_pass_test_gate` |
| 16, 20 | approval and evidence of other snapshots given to the gate | G `test_an_approval_or_evidence_about_other_files_never_passes_the_gate` |
| 17 | everything holds: `done` | G (all the workflow tests above) |
| 19 | approval with a required criterion without proof | G `test_an_external_check_pauses_the_task_once_and_its_evidence_completes_it_without_an_agent` |
| all | at every checkpoint: done or `PASS` with an unsettled open blocking finding, or an approval of other files than the test results | C, with `PATCHRONDO_ALL_CHECKPOINTS=1` |

Run against the `gate.py` of `a0bc8b5`, the gate rule test fails (`PASS`
for snapshot B); the six other new tests pass there, which is the evidence
that the loop already behaved so.

**A blocking finding waiting for a verification** (asked for after
`268b82d`). A change the code needs, about no criterion, that an approval
left out is `PENDING_VERIFICATION` and keeps `blocking` as last reported.
The flag keeps nothing open by itself, by policy: the finding names the
approval that left it out, and that approval is the one thing that may
let the task complete. When the files change it stops counting (section
17), the code is no longer approved, and the gate cannot pass until a
reviewer approves the files as they are; that reviewer's prompt lists the
finding with its ID and status. If it reports the problem again, the
finding is `OPEN` and the approval a request for changes (`FAIL`, back to
the developer); if it leaves it out, the task may complete on that new
approval, with the finding still `PENDING_VERIFICATION`, never `RESOLVED`.
So no `PASS` rests on an approval of other files, and none on a review that
reported the problem. Making the flag decide would block forever every
task that ever had a request for changes: nothing sets `RESOLVED`.

Validation on November 4, 2026, with neither `claude` nor `codex` found by
`shutil.which` (native Windows: `.local\bin`, WinGet links and VS Code
extensions removed from `PATH`; WSL2: `~/.local/bin`, `/usr/local/bin` and
`/mnt/*` removed), on the final sources:

| Check | Platform and result | Exit status |
|---|---|---|
| `test_gate` | Native Windows, Python 3.13.3 and 3.11.3: 33 tests passed each | 0 |
| `test_findings`, `test_acceptance`, `test_provenance`, `test_workflow`, `test_history`, `test_recovery_checks`, `test_verification` | Native Windows, Python 3.13.3: 233 tests, 228 passed, 5 skipped (POSIX, WSL2 or pytest only) | 0 |
| `test_coherence` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Native Windows, Python 3.13.3 and 3.11.3: 9 tests passed (72 s, 84 s) | 0 |
| `test_gate`, `test_provenance`, `test_findings`, `test_workflow` | WSL2, Python 3.12.3: 132 tests passed, none skipped | 0 |
| `test_coherence` with `PATCHRONDO_ALL_CHECKPOINTS=1` | WSL2, Python 3.12.3: 9 tests passed | 0 |
| Protections | WSL2, Python 3.12.3: 302 of 302 removed safeguards detected, 0 missed (3 of them new) | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Publication scanner | 136 files checked, six findings: four images (binary, unchanged), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |

Every provider was scripted: no model was called. Not run: the whole
unittest suite, the package build and `twine check` (CI's); anything on
macOS; the browser check (the page does not read the gate record, and no
file of the interface changed); the real Codex sandbox tests (the
environment check did not change). The CI run of `a0bc8b5` (41914441234,
success) is about that commit and says nothing about this change; the run
of `268b82d` is in the status above.

The test added on top of `268b82d` was run on November 4, 2026 with the
other tests of its module: `test_gate`, native Windows, Python 3.13.3 and
3.11.3, and WSL2, Python 3.12.3, 34 tests passed each, exit status 0.
Over the same final sources: protections on WSL2, 302 of 302 removed
safeguards detected, 0 missed; real-clock recovery on WSL2, 10/10;
reliability `--repeat 3`, WSL2 42 passed, 0 failed, 0 skipped, and native
Windows 30 passed, 0 failed, 12 skipped (the POSIX scenarios); the
publication scanner with the same six findings (exit status 1). With the
`gate.py` of `a0bc8b5` in a scratch copy, only the gate rule test of the
rule and workflow cases failed (1 of 30).

**Limits that remain.** Files Git ignores are not part of the snapshot of a
review (a check can declare the ones it reads as `inputs`). A finding of the
developer that a later approval left out stays `PENDING_VERIFICATION` and
does not keep the task open: the approval of the current files by a reviewer
shown that finding is the verification this version has; nothing sets
`RESOLVED`. A finding about no criterion that asks for a check, a decision
or an action is not blocking: the task waits only for its criteria. When
the findings record cannot be read, the gate reports it (`unreadable`) and
decides as before, from the approval and the criteria. The gate trusts the
ledger as far as its chain does.

**Verdict: READY for this change**, on the checks above. This is not a
release-readiness verdict.

## Acceptance gate (November 4, 2026)

This section covers changes on top of `abfb476`: the new `gate.py`;
`acceptance.py` (`Basis`, `Acceptance.basis`, `_Proofs.sources` and
`positive`, `evidence_refs` in the review schema, the reviewer's brief),
`core.py` (`_gate`, `_complete`, `_held`, `CompletionRefused`, the review and
`validate` stages, `parse_review`, the idempotent Resume of
`completion_refused`), `report.py` and `static/js/tasks.js`; the new
`tests/test_gate.py` (27 tests) and a correction of
`tests/test_provenance.py`; 15 new mutation protections and one whose
pattern moved; ARCHITECTURE section 18, SECURITY, USAGE, TESTING, ROADMAP,
README, PUBLISHING and the changelog. The package version is unchanged, 0.2.1.

**Asked for.** The user's "0.35 Phase 2 / Step 3": a deterministic acceptance
gate that alone decides whether a task may be completed, from trustworthy,
current and pertinent evidence; a reviewer aware of the evidence that cannot
make a requirement satisfied; routing of failures, blockers and
reverification without wasted iterations; mandatory on every path to `done`,
Resume included; built on the existing acceptance, ledger, provenance,
capabilities and findings, without a parallel decision engine.

**Before.** Read in the code of `abfb476`: the acceptance record already
kept the approval of the code apart from completion (`RELEASE_READY` needs
every required criterion verified from the ledger), capability-aware
statuses kept the developer out of what it cannot do, and pauses at
`validate` called no agent. Two places completed a task, both through
`_complete`, without comparing the files again after the last judgement.
With `PATCHRONDO_VERIFICATION=0` a task with configured `verification`
checks was completed without running them; with `PATCHRONDO_PROVENANCE=0`
the `inputs` and `same_environment` a check declares were not compared. A
scratch script ran both cases on the sources of `abfb476` and on the changed
sources with the same hook (on `core._sync`, which both have): `abfb476`
completed both tasks (`done`, the configured check never ran); the changed
sources paused them (`stale_tests`; `completion_refused`). There was no
structured completion decision, no typed reason for a criterion's status
and no way for a reviewer to cite evidence.

**Decisions.**

- The gate reads the acceptance record as judged and `provenance.recorded`;
  it judges no criterion itself. A criterion's reason is a fixed code set in
  `_judge` beside its status.
- Findings decide nothing (section 14 of ARCHITECTURE): `blocking` is kept
  as last reported and stays `OPEN` after its criterion is verified, so
  deciding on it would block such tasks forever. The gate reports findings
  against the criteria as they are; "no blocking finding open" holds by
  construction.
- No event was added and pauses that wait for a person keep their kinds and
  words, so `DECIDED` in `tests/test_findings.py` holds; the gate is a detail
  of `code_approved`, `task_completed` and `task_paused`. One new pause kind,
  `completion_refused`, only for a task whose required criteria are all
  verified and that the gate refuses.
- `evidence_refs` is required by the schema (strict structured output needs
  every field) and optional when parsed. References are recorded, never
  proof.
- Gate profiles are not implemented: one policy, `standard`.

**Found during validation.** Two existing tests compare `report.md`: one
counts event rows by "· `", the other compares the reports of two equal
runs. The first version of the "Completion gate" section broke both (an
extra separator; the gate ID, which depends on the task's ledger). The
section now uses other separators and leaves the ID out. One mutation
("a record that was not judged passes the gate") was missed in the first
full run: the test's record was stopped by an earlier rule; a case only
that rule catches was added and the mutation is detected. The CI failure of
`abfb476` (`os.stat_result` with Windows-only fields) is corrected in the
test.

Validation on November 4, 2026, with neither `claude` nor `codex` found by
`shutil.which` (native Windows: `.local\bin`, WinGet links and VS Code
extensions removed from `PATH`; WSL2: `~/.local/bin`, `/usr/local/bin` and
`/mnt/*` removed), on the final sources unless said otherwise:

| Check | Platform and result | Exit status |
|---|---|---|
| Whole unittest suite | Native Windows, Python 3.13.3: 800 tests, 780 passed, 20 skipped (before the last edit of `tests/test_gate.py`, a test added to one case; that module was run again below) | 0 |
| `test_gate`, `test_acceptance`, `test_findings`, `test_history`, `test_coherence`, `test_provenance`, `test_live_activity`, `test_criteria_ui`, `test_workflow`, `test_recovery_checks` | Native Windows, Python 3.11.3: 252 tests, 251 passed, 1 skipped | 0 |
| `test_gate` (final) | Native Windows, Python 3.13.3 and 3.11.3: 27 tests passed | 0 |
| The 23 modules the protections use | WSL2, Python 3.12.3: 718 tests, 702 passed, 16 skipped | 0 |
| `test_history`, `test_gate`, `test_provenance` | WSL2, Python 3.12.3: 91 tests passed, none skipped | 0 |
| `test_coherence` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Native Windows, Python 3.13.3: 9 tests passed in 74 s | 0 |
| Protections | WSL2, Python 3.12.3: 299 of 299 removed safeguards detected, 0 missed (15 of them new), 755 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.05 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 156.0.8078.80 headless: 355 passed, 0 failed | 0 |
| Publication scanner | 136 files checked, six findings: four images (binary, unchanged), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |

Every provider was scripted: no model was called. Remote `main` was
`abfb476` when checked on November 4, 2026; its CI run 41901150009 failed
for the test corrected here and says nothing about this change. Not run:
anything on macOS, and Python 3.13 on Linux, where that test failed (CI runs
them); the package build and `twine check` (CI's); the opt-in tests in the
real Codex sandbox (the environment check did not change); the real pytest
test (pytest is not installed).

**Limits that remain.** The gate trusts the ledger as far as its chain does:
someone with the user's rights can rewrite the ledger and `state.json`
together. Between the last comparison in `_complete` and the write of
`state.json` nothing is compared again, and the task lock does not keep
another program from writing the worktree. `next_action` names what comes
next; the routing of the loop is unchanged (a failed check by the user still
reaches the developer through `awaiting_validation` and a Resume). The page
receives `state.gate` but shows only the new pause's words; the Verification
Center is a later step. `evidence_refs` and outcomes per criterion have not
been confirmed with an authorized real run. Gate profiles are not
implemented.

**Verdict: READY for this change**, on the checks above. This is not a
release-readiness verdict.

## Provenance and invalidation of evidence (November 4, 2026)

This section covers changes on top of `e9eec80`: the new `provenance.py`;
`gitops.py` (the fingerprint), `evidence.py` (`Ledger.sound`,
`artifact_state`), `verification.py` (`Check.digest`, `inputs`,
`same_environment`, `inputs_digest`, the record's `check.config_sha256`),
`acceptance.py` and `core.py`; the new `tests/test_provenance.py` (48 tests);
28 new mutation protections and one whose pattern moved; ARCHITECTURE
section 17 and sections 2, 14 and 16, USAGE, SECURITY, TESTING, ROADMAP,
README and the changelog. The package version is unchanged, 0.2.1.

**Asked for.** The user's "0.35 Phase 2 / Step 2": a workspace fingerprint,
a provenance and an integrity validator, an invalidation engine, the
preparation of reverification and the integration with the existing
acceptance, review, checkpoints and recovery; with the result of a check
kept apart from whether its evidence can still be used, nothing rewritten,
legacy records never promoted, and no new registry, runner, decision engine
or agent.

**Before.** Read in the code of `e9eec80`: `evidence.outdated` invalidated
records about other files and records whose artifacts changed;
`test_context` kept the loop from reusing results after a change of the
files or of the checks; `_Proofs` counted only the latest run. A record did
not name the configuration of its check, so a check changed or removed after
it passed left a counting record that the page showed as proof. Ignored
inputs and the environment were never compared. `Ledger.counts` accepted a
record of another schema version or with another executor if the chain held
it. `gitops.fingerprint` hashed a name that is not UTF-8 as a missing file,
read files behind a junction, did not see changes inside a nested repository
once its status line was set, and hashed a file changing under it.
`artifact_changed` followed a link that replaced an artifact.

**Decisions.**

- The existing ledger, runner, invalidation records and test context are
  extended; `provenance.py` holds the judgement only. Validity
  (`VALID`, `STALE`, `INVALID`, `UNKNOWN`) is not a result: no record is
  rewritten and `verification.STALE` stays unused.
- What cannot be proved unchanged is not reused: records without the
  configuration of their check (`CHECK_UNIDENTIFIED`), unknown inputs and
  missing snapshots are invalidated and run again, never promoted to
  `VALID`. An entry of `tests.commands` recorded before is judged by its
  command, which the record holds, so a task saved before the runner still
  resumes without running its tests again (`test_a_task_saved_before_the_runner_resumes_unchanged`).
- Records of another schema version or executor never count and are not
  invalidated by this version, so a later version can still read its own.
- The fingerprint keeps the digest of earlier versions for an ordinary copy,
  checked against the earlier function in a test and on this repository
  with Python 3.13.3 and 3.11.3 (the same digest), so no saved evidence is
  invalidated by the upgrade alone.
- The new settings change the identity of a check and the test context only
  when they are set, so `DECIDED` in `tests/test_findings.py` and the
  context of saved tasks are unchanged.

**Found during validation.** The first WSL2 run of `tests/test_provenance.py`
failed 30 of 48 tests: `stat.IO_REPARSE_TAG_MOUNT_POINT` exists only in
Python's Windows builds, so every fingerprint raised `AttributeError` on
Linux and macOS. `gitops.MOUNT_POINT` now holds the value of `winnt.h`; all
checks below ran after that correction. The same run showed that both CLIs
are also installed in `/usr/local/bin` under WSL2; every WSL2 run below
removed that folder from `PATH` too and checked with `shutil.which` that
neither CLI could be found before it started.

**Checked against the change.** Each new safeguard has a mutation that
removes it; on native Windows (Python 3.13.3) 28 of the 29 entries added or
changed were detected before the full run. The one missed there, "an
artifact replaced by a link is intact", needs a link whose own time can be
set, which Windows does not allow; it was detected under WSL2 in the full
run.

Validation on November 4, 2026, with neither `claude` nor `codex` found by
`shutil.which`, on the final sources:

| Check | Platform and result | Exit status |
|---|---|---|
| Whole unittest suite | Native Windows, Python 3.13.3: 773 tests, 753 passed, 20 skipped | 0 |
| `test_provenance`, `test_verification`, `test_acceptance`, `test_coherence`, `test_history`, `test_findings`, `test_criteria_ui`, `test_recovery_checks`, `test_workflow` | Native Windows, Python 3.11.3: 252 tests, 247 passed, 5 skipped | 0 |
| `test_provenance` | Native Windows, Python 3.13.3 and 3.11.3: 48 tests, 47 passed, 1 skipped (a name that is not UTF-8) | 0 |
| `test_verification`, `test_provenance` | WSL2, Python 3.12.3: 100 tests, 98 passed, 2 skipped (job objects; real pytest) | 0 |
| `test_coherence` with `PATCHRONDO_ALL_CHECKPOINTS=1` | Native Windows, Python 3.13.3: 9 tests passed in 66 s; WSL2, Python 3.12.3: 9 passed in 17 s | 0 |
| Protections | WSL2, Python 3.12.3: 284 of 284 removed safeguards detected, 0 missed (28 of them new), 766 s | 0 |
| Real-clock recovery | WSL2: 10/10 checks passed; retry 0.06 s after the planned time | 0 |
| Reliability, `--repeat 3` | WSL2, Python 3.12.3: 42 passed, 0 failed, 0 skipped | 0 |
| Reliability, `--repeat 3` | Native Windows, Python 3.13.3: 30 passed, 0 failed, 12 skipped (the crash and interrupt scenarios need POSIX) | 0 |
| Browser, all twelve scenarios | Native Windows, Python 3.13.3, Chrome 156.0.8078.80 headless: 355 passed, 0 failed | 0 |
| Publication scanner | 134 files checked, six findings: four images (binary; `docs/assets/patchrondo-workflow-v3.png`, added in `e9eec80`, reviewed by eye: a workflow diagram with nothing private), and `.claude/` and `debug.log`, both ignored by Git and not written for this change | 1 |
| Baseline before the change | Native Windows, Python 3.13.3, sources of `e9eec80`: the six modules `test_verification`, `test_acceptance`, `test_history`, `test_findings`, `test_coherence`, `test_workflow`, 192 tests, 188 passed, 4 skipped; on the changed sources the same 192 gave the same result | 0 |

Every provider was scripted: no model was called. Remote `main` was
`e9eec80` when checked on November 4, 2026, with CI run
[39329391851](https://github.com/luigiggigo/patchrondo/actions/runs/39329391851)
successful for that commit only; it says nothing about this change. Not run:
anything on macOS (CI runs it there); the package build and `twine check`
(CI's); the opt-in tests in the real Codex sandbox (the environment check
did not change); the real pytest test (pytest is not installed).

**Limits that remain.** Invalidation compares states: any change to a file
Git does not ignore makes every check result stale, whether or not the check
reads it (no test impact analysis). Nothing is signed: someone with the
user's rights can rewrite the ledger with its chain, and the record says
what was observed, not that the code is correct. `same_environment`
compares PatchRondo's interpreter and computer, not the toolchain a check
starts. Undeclared ignored files, submodules never initialized, installed
packages and the network stay outside the fingerprint. An artifact with the
size and time it was hashed with is not read again. The page receives
`validity` and `causes` but does not show them yet. The publication status
sections of this file, PUBLISHING and README still describe the check of
October 18, 2026; they were not refreshed with this change.

**Verdict: READY for this change**, on the checks above. This is not a
release-readiness verdict.

---

[Next · A refused stop is said by agent steps and the earlier test stage (October 18, 2026)](2026-10-processes.md)
