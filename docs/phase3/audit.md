[Index](../README.md) · [Roadmap](../ROADMAP.md) · [Status](../STATUS.md)

# Phase 3 audit: gap matrix and storage decision

Audit of December 20, 2026 for the proposal *PatchRondo Phase 3: measurable
autonomy, verified memory and Strategy Recovery* (version 1.0, November 7,
2026). It covers Steps 01 and 02 of that plan: what the source does today,
what is missing, which contracts and storage to reuse, and the baseline.

**Follow-up, December 20, 2026.** PR 1 of section 8 (Steps 03 and 04) is
implemented after this audit. The sections below keep the state that was
audited. [What changed since](#10-follow-up-run-ledger) is at the end.

This document implements nothing. Run Ledger, Strategy Recovery, project
memory and Evaluation Lab are names of the proposal. None exists in the
source unless a row below says so with a reference. The code is the authority
on current behavior.

## 1. Scope and method

| Item | Value |
| --- | --- |
| Source audited | `29e12f3` plus the changes recorded in the [changelog](../../CHANGELOG.md) for December 20, 2026 |
| Method | Reading of the modules and tests named below, the test suite, and two observations with scripted providers (section 5) |
| Providers | No model was called. Real calls are [blocked](../STATUS.md), so nothing here describes the behavior of a real model |

States: `PRESENT`, `PARTIAL`, `ABSENT`, `UNKNOWN`. Risk is the risk of
regression if the area is changed: Low, Medium, High. Actions: reuse, extend,
fix, defer.

## 2. Summary

- Control of the loop and verification of the work are in place. Task
  contract, capabilities, evidence, gate, progress signals, stagnation count,
  attempts, budgets and recovery each have one authoritative module. Phase 3
  must not add a second one.
- The history is already most of a run ledger. It lacks the provider, the CLI
  version, the effective model, an identity for runs outside native Windows,
  and a record of what retrieval returned.
- Stagnation is detected and stops the task, only for a task that opted in to
  adaptive execution. Nothing then proposes another approach: **Strategy
  Recovery is absent**.
- **Project memory is absent.** Local retrieval indexes files of the project,
  not experience.
- **The Evaluation Lab is absent.** Deterministic fixtures to start one exist.

## 3. Gap matrix

### 3.1 Workflow, contract and evidence

| Function and integration point | State | Evidence | Gap | Risk | Action |
| --- | --- | --- | --- | --- | --- |
| Entry point and state model | `PRESENT` | `core.run_task`, phases `develop`, `test`, `review`, `validate`, `complete`; statuses `ready`, `running`, `paused`, `done`, `blocked`; `test_workflow.py` | None for Phase 3 | High | reuse |
| Task contract, criteria | `PRESENT` | `acceptance.Acceptance`, `Criterion`, `Status`, `Basis`; `test_acceptance.py` | No `contract_amended` event: criteria are fixed at creation and a review can only make one ask for more | Medium | reuse, defer amendment |
| Capabilities per role | `PRESENT` | `capabilities.py` (`verified`, `declared`, `absent`, `unknown`), `preflight.py`, `environment.py`; `test_preflight.py`, `test_sandbox_real.py` | The states are named differently from the proposal. Keep the current names | Medium | reuse |
| Evidence ledger and validity | `PRESENT` | `evidence.py`, `provenance.Validity`; `test_provenance.py` | None | High | reuse |
| Verification runner | `PRESENT` | `verification.Runner`; `test_verification.py` | None | High | reuse |
| Completion gate | `PRESENT` | `gate.Decision`, `core._complete`; `test_gate.py` | Only the `standard` policy exists. The proposal's Fast, Standard and Strict must not be confused with `execution.ExecutionProfile`, which sets budgets | High | reuse, defer profiles |
| Code ready apart from completed | `PRESENT` | `acceptance.Code`, `acceptance.Outcome` (`AWAITING_VALIDATION`) | None | Medium | reuse |
| Findings with stable identity | `PRESENT` | `findings.py`, two fixed rules, never similarity; `test_findings.py` | A problem reported in new words without its `finding_id` gets a new ID | Medium | extend (show a possible duplicate, never merge it) |

### 3.2 Events and measurement

| Function and integration point | State | Evidence | Gap | Risk | Action |
| --- | --- | --- | --- | --- | --- |
| Append-only events with IDs | `PRESENT` | `history.append`, `WE-NNNN`, saved in the checkpoint they describe; `test_history.py` | No `correlation_id` or `causation_id`. Attempts, records and findings are named by ID, which is enough to rebuild most chains | Medium | extend |
| Identity of a run | `PARTIAL` | `process.run_id`, set by `control.Watcher` | Only on native Windows, where Stop needs it (`control.enabled`). Elsewhere `run_started` has no `run` | Low | extend |
| Provider, model and CLI version of a step | `PARTIAL` | `AttemptRecord.provider` and `settings_digest` for the current step; `core._configured` puts a configured model in the event | `development_started`, `review_started` and `attempt_started` name neither provider nor CLI version. The CLI version is kept only as text of the last environment check. The model a CLI chose by default is only in the activity journal | Low | extend |
| Tool results | `PRESENT` | `activity.py`, `streams.py`, joined with the attempt by `attempt_id` | The journal is an observation and may be incomplete. It must stay out of decisions | Low | reuse |
| Durations | `PRESENT` | `elapsed_seconds` of attempts (monotonic clock), duration of checks in the ledger | Time spent waiting for a quota is not summed apart from work | Low | extend |
| Token usage | `PARTIAL` | `execution.Usage` with `OBSERVED`, `UNKNOWN`, `NOT_APPLICABLE`; Codex tokens in `streams.CodexStream.tokens` | Claude's token usage is never read and is recorded as unknown | Low | extend |
| Cost | `ABSENT` | No field in `src/patchrondo` holds a price or a cost | Record it only as observed, or as an estimate that names its method. Absent today, so never shown as zero | Low | extend |
| Redaction | `PRESENT` | `activity.redact`, applied by `history`, `evidence`, `activity` and `bundle` | Best effort on known shapes of credentials | Medium | reuse |
| Timeline rebuilt without the stream | `PRESENT` | `execreport.build`, `App.execution_view`, `state.json`; a journal cursor that no longer fits is answered with `reset` | None | Medium | reuse |
| What retrieval returned | `ABSENT` | `core._context` records a failure only (`retrieval_failed`) | No event names the excerpts given to an agent | Low | extend |

### 3.3 Progress, blockers and recovery

| Function and integration point | State | Evidence | Gap | Risk | Action |
| --- | --- | --- | --- | --- | --- |
| Progress assessment | `PRESENT` | `progress.Signal`, `progress.assess`; `test_progress.py` | None | High | reuse |
| Stagnation threshold | `PARTIAL` | `adaptive.decide`, `execution.no_progress_windows` (default 2, 1 to 10); `test_adaptive.py` | Applies only with `execution.adaptive`. Otherwise the same request repeats up to `workflow.max_iterations` (section 5) | High | extend (shadow ruling first) |
| Blocker classification | `PARTIAL` | `execution.AttemptOutcome`, `OUTCOME_OF_KIND`, `repair.PROBLEMS`, `gate.Action`, `acceptance.Basis` | Classes are spread over four vocabularies, with no stated certainty and no link from a blocker to the findings it explains | Medium | extend (one read-only mapping) |
| Quota | `PRESENT` | `recovery.py`; `test_recovery.py` | A quota failure is recognized from the text of a CLI error (`providers._ERROR_KINDS`), bounded by the caps. The HTTP status Claude reports in `api_retry` stays in the journal | High | reuse, extend the signal |
| Transient failures | `ABSENT` | A timeout or a connection error pauses the task (`timeout`, `agent_error`) | No bounded retry with backoff. A pause is safe, so this is autonomy, not a defect | High | defer |
| Turn limit and iteration budget | `PRESENT` | `claude_max_turns` limits one call; `execution` limits calls, turns and seconds of a step and a task; `workflow.max_iterations` limits the loop; `test_budgets.py`, `test_auto_continuation.py` | None. The budgets are separate and a task keeps the ones it started with | High | reuse |
| Crash, uncertain attempt | `PRESENT` | `reconciliation.py`, `core._settle_attempts`; `test_reconciliation.py` | None | High | reuse |
| Lock and checkpoint | `PRESENT` | `storage.TaskLock`, `storage.save_json`; `test_lock_recovery.py` | None | High | reuse |
| External side effects | `ABSENT` | PatchRondo creates worktrees and, on request, a first local commit. It never pushes, opens a pull request or publishes; an authorization records a decision and runs nothing | No `operation_id` or `UNKNOWN_OUTCOME` is needed until an external operation exists | High | defer |
| Choice of another strategy | `ABSENT` | `adaptive.RECOMMENDATIONS` is fixed text. A Resume starts the next iteration with the same kind of prompt | Catalog, signature of an attempt, selection, limit on switches, expected evidence | High | build (PR 4) |
| Change of provider | `ABSENT` | A task keeps its `developer` and `reviewer` | Changes cost, tools and policy. Needs a decision of the user | High | defer |

### 3.4 Memory, evaluation and interface

| Function and integration point | State | Evidence | Gap | Risk | Action |
| --- | --- | --- | --- | --- | --- |
| Task memory | `PRESENT` | `continuation.py`: a brief labels each fact `VERIFIED`, `OBSERVED`, `REPORTED` or `UNKNOWN` | None | Medium | reuse |
| Project memory | `ABSENT` | No module keeps an experience across tasks | Types, write gate, states, conflicts, retrieval, switch | Medium | build (PR 5) |
| Text index | `PRESENT` | `rag.py`, SQLite FTS5 with BM25 from the standard library; `test_rag.py` | It holds project files. Memories need their own table, filters and states | Low | extend |
| Deterministic scenarios | `PARTIAL` | `tools/reliability_e2e.py`: 7 scenarios in 2 pairings; `tools/recovery_checks.py`: mutations of protected safeguards | Pass or fail only. No case format, no baseline against candidate, no holdout | Low | extend |
| Agentic evaluation | `ABSENT` | Real calls are blocked | Needs the provider validation that Step 15D still waits for | Low | defer |
| Execution and Verification views | `PRESENT` | `static/js/views`, `execreport.py`, `bundle.py`; `tools/ui_e2e.py` | No view of memories or of an evaluation, because neither exists | Medium | extend later |
| Cleanup of old task files | `ABSENT` | Task folders are kept until the user deletes them | A retention rule needs a decision of the user | Medium | defer |

### 3.5 Questions the proposal asked to check

- `tools/provider_e2e.py` without `--run-fixture-tests` ends at the missing
  test consent, before any review, and prints the reviewer's checks as not
  exercised (`test_provider_e2e.py`). Today a real call is refused earlier
  still, by the [containment](../architecture/providers.md).
- Tools of each role on Windows: the real Codex sandbox is probed without a
  model (`test_sandbox_real.py`), and `tools/provider_inventory.py` lists what
  each command offers. What a real model does with those tools is `UNKNOWN`.
- Streaming: `/activity/stream` and `/activity` page through the journal with
  a cursor; `/execution` and `/verification` read saved records (`ui.py`).

## 4. Acceptance matrix

Coverage by automated tests with scripted providers. A fixture does not show
that a real configuration works.

| ID | State | Evidence, or what is missing |
| --- | --- | --- |
| AT-01 | `PARTIAL` | `test_two_verified_iterations_without_progress_pause_then_a_resume_starts_the_next_one`. Only with adaptive execution |
| AT-02 | `PRESENT` | `test_files_changed_without_verification_is_activity_and_no_verified_progress` |
| AT-03 | `PRESENT` | `test_a_failed_check_that_passes_is_verified_progress_not_stagnation` |
| AT-04 | `PRESENT` | `test_a_claim_of_the_developer_is_no_evidence` |
| AT-05 | `PRESENT` | `test_evidence_about_other_files_is_stale_and_keeps_its_result` |
| AT-06 | `PRESENT` | `test_a_task_that_needs_what_nobody_here_can_do_stops_after_one_iteration` |
| AT-07 | `PRESENT` | `test_reading_denied_is_an_access_problem`, and the real sandbox in `test_sandbox_real.py` |
| AT-08 | `PRESENT` | `test_a_turn_limit_is_continued_once_in_the_same_step_with_a_brief_and_a_smaller_call`, `test_without_the_option_a_turn_limit_pauses_as_before` |
| AT-09 | `PRESENT` | `test_auto_resume_waits_for_the_provider_reset_then_completes`, `test_no_lock_is_held_while_waiting` |
| AT-10 | `PRESENT` | `test_a_crash_never_starts_a_call_twice`, `test_a_crash_before_or_after_a_checkpoint_neither_duplicates_nor_reinterprets` |
| AT-11 | `ABSENT` | PatchRondo performs no remote operation to reconcile |
| AT-12 | `PRESENT` | `test_an_external_check_pauses_the_task_once_and_its_evidence_completes_it_without_an_agent` |
| AT-13 | `PRESENT` | `test_an_unusable_answer_twice_settles_nothing_and_is_not_followed_again` |
| AT-14 | `PRESENT` | `test_an_issue_repeated_word_for_word_is_linked_only_when_one_finding_matches` |
| AT-15 | `PARTIAL` | `test_an_explicit_link_keeps_the_identity_through_new_words_and_another_line`. Without the ID the identity changes; the stagnation count does not (section 5) |
| AT-16 to AT-18 | `ABSENT` | Strategy Recovery |
| AT-19 to AT-22 | `ABSENT` | Project memory |
| AT-23 | `PRESENT` | `test_details_are_bounded_redacted_json`, `test_known_tokens_are_redacted_from_logs_and_records` |
| AT-24 | `ABSENT` | Evaluation Lab |
| AT-25 | `PRESENT` | `test_a_task_left_by_the_sources_before_findings_and_workflow_events_runs_on` |
| AT-26 | `PARTIAL` | `test_usage_the_cli_did_not_report_is_charged_as_its_turn_limit`. Usage can be unknown; cost has no field yet |
| AT-27 | `PRESENT` | `test_a_turned_off_runner_never_completes_a_task_whose_checks_it_skips` |
| AT-28 | `PRESENT` | `test_a_cursor_that_does_not_fit_is_answered_with_the_end_and_reset` |

## 5. Observations

Two tasks were run with the scripted providers of `tests/test_adaptive.py`.
The reviewer asked for changes at every iteration and the developer wrote a
different wrong value each time.

| Configuration | Result |
| --- | --- |
| Adaptive execution, threshold 2, the same defect in new words without its `finding_id` | Paused with `no_progress` after 2 iterations. The findings were `RF-001` and `RF-002`, and `repeated_findings` was not given. The count is right because it depends on verified progress, not on the identity of findings |
| The same task resumed, still no progress | One more iteration, then paused again with a count of 3 |
| No `execution` section, 5 iterations allowed | 5 developer and 5 reviewer calls, then `max_iterations_reached`. No attempt event was written |

A task of 8 such iterations, with adaptive execution and one Resume per pause,
kept 108 events in 32 KB of history, in a `state.json` of 77 KB: about 4 KB
for each iteration. `workflow.max_iterations` is at most 50.

## 6. Storage decision

Extend what exists. Add no database and no second event file.

| Data | Where | Reason |
| --- | --- | --- |
| Events of a run | `state["history"]`, written by `history.append` with new optional details | Saved in the same atomic write as the state they describe. A separate event file could disagree with the state after a crash. The measured size does not call for one |
| Proof | `evidence.jsonl`, unchanged | It stays the only source that verifies anything |
| Activity | `activity.jsonl`, unchanged | Observation only |
| Strategy decisions | One event for each decision, and the current one under its own versioned key in `state.json`, like `adaptive` | Read strictly, and paused when it cannot be read |
| Memories | One append-only JSONL file in each project's state directory, with the hash chain of `evidence.py` | Revisions and invalidations are later records. Nothing is overwritten |
| Index of memories | Separate tables in the SQLite index, rebuilt from that file | Derived data that can be deleted, as the project index is today |
| Evaluation runs | JSON reports written by a tool, outside any task | They never influence a task |

Rules for every new field: optional when read, absent in older tasks, never
filled in afterwards, and refused when a newer version wrote it. No existing
file is migrated.

## 7. Decisions asked by the proposal

| Question | Answer from the audit | Default proposed |
| --- | --- | --- |
| 1. Storage in use | JSON state, two JSONL files, run folders, one SQLite index | Section 6 |
| 2. Contracts already present | Criteria, evidence, findings, progress, gate, attempts, budgets | One authority each, as in section 3 |
| 3. Behavior on Windows | Access lists, sandbox, Stop and locks have tests on the real system | Keep both real sandbox runs, Python 3.11 and 3.13, before a release |
| 4. Telemetry of the CLIs | Claude reports turns, Codex reports tokens | Read Claude's usage; keep `unknown` |
| 5. Provider switching | Not possible today | Off. Opt-in, with its own budget, after real validation |
| 6. Text index | FTS5 is available and used | FTS5. No embeddings without a measured gain |
| 7. Retention of a paused task | Kept until the user deletes it | Keep it. A cleanup is always a request of the user |
| 8. Tests that run by themselves | Only configured checks with `tests.enabled` and `tests.trust_acknowledged` | Unchanged |
| 9. Stagnation threshold | 2, configurable | 2. Calibrate on the Evaluation Lab |
| 10. Authorizations in a short flow | A grant is recorded and runs nothing | Unchanged |

These are defaults to confirm before the step that uses them, not decisions
already taken.

## 8. Order of the work

1. **PR 1.** Add provider, effective model, CLI version and run identity to the
   events; read Claude's usage; record retrieval references. Additive fields
   only. Turn the observations of section 5 into the first evaluation cases.
2. **PR 2.** One read-only mapping from the four vocabularies to blocker
   classes, with its signal and certainty. Record the stagnation ruling for
   tasks that did not opt in, without acting on it.
3. **PR 3.** Evaluation runner and report. Capture the scripted baseline
   and [comparison metrics](../ROADMAP.md#comparison-metrics) before changing behavior.
4. **PR 4.** Strategy catalog, signature, selection and limit, off by default.
5. **PR 5.** Project memory with a write gate, off by default.
6. **PR 6.** Views for comparisons, strategies and memory provenance.

PRs 1–3 can run without a model. Measuring whether a strategy or a memory helps
needs real calls, which stay blocked until Step 15D closes.

## 9. Baseline

December 20, 2026, on the audited source. All providers were scripted.

| Check | Platform | Result |
| --- | --- | --- |
| Whole test suite, four shards | Windows 11, Python 3.13.3 | 1,670 tests: 1,639 passed, 30 skipped, 1 failed (below) |
| `test_supervision.py` again with the interpreter itself | Windows 11, Python 3.13.3 | 21 tests passed or skipped, none failed |
| Whole test suite, four shards | WSL2, Python 3.12.3 | 1,670 tests: 1,629 passed, 41 skipped |
| Reliability scenarios, 3 repetitions | Windows 11 | 30 passed, 12 skipped (they need POSIX signals) |
| Reliability scenarios, 3 repetitions | WSL2 | 42 passed |
| Recovery with the real clock | WSL2 | 10 of 10 |
| Removed safeguards noticed by the tests | WSL2 | 686 of 686, one after its missing test was added (below) |
| Dashboard in the browser | Windows 11 | 505 of 505 |

The failure is `test_a_live_process_of_the_job_keeps_it_alive_and_closing_the_job_stops_it`.
It counts the processes of a job and expects one. In a virtual environment on
Windows, `python.exe` starts a second process, so the count is two. It fails
every time there and passes with the interpreter of the installation. The
safeguard is not affected.

Follow-up to this baseline: the test now counts distinct launcher and
heartbeat writer PIDs. It still checks that the lock stays held while the
job is active and that the heartbeat stops when the job closes.

The run with safeguards removed found one that no test exercised any more: the
last check of a resume command, which refuses a second session or a new one.
Since `18c7585` those arguments are refused earlier, so the check was never
reached. `test_the_resume_form_checks_the_finished_command_itself` now covers
it. It came after the two whole-suite runs, which is why they count 1,670 tests.

This is a baseline of the orchestration. It holds no success rate, cost or
time of real work: none can be measured before real calls are admitted.

## 10. Follow-up: run ledger

December 20, 2026. Steps 03 and 04, with the defaults proposed in sections 6
and 7 for storage and telemetry: existing files, additive fields, unknown kept
as unknown. Details are in
[workflow history](../architecture/history.md#runs-and-what-their-calls-used).

| Row of section 3.2 | Then | Now |
| --- | --- | --- |
| Identity of a run | `PARTIAL` | `PRESENT`: `run_id` on every event of a run, on each platform |
| Provider, model and CLI version of a step | `PARTIAL` | `PRESENT` in the events that start a step and end a call. Codex does not report its default model |
| Durations | `PRESENT` | The wait for a quota is reported apart from the calls |
| Token usage | `PARTIAL` | `PRESENT` for both providers, by kind |
| Cost | `ABSENT` | `PARTIAL`: Claude Code's own estimate, with its method. Codex reports none |
| What retrieval returned | `ABSENT` | `PRESENT`: path, lines and digest of each excerpt |

AT-26 is `PRESENT` with `test_what_is_not_reported_or_reported_as_zero_stays_unknown`
and `test_the_cost_of_a_resumed_session_is_not_taken_for_the_calls`. AT-24 is
still `ABSENT`: `tests/evaluation_cases.py` defines the cases of section 5, and
the runner that compares two versions on them belongs to PR 3.

Still open in section 3.2: events have no `correlation_id` or `causation_id`.
IDs of attempts, findings and ledger records link them. The task of section 5
with 8 iterations now saves a `state.json` of about 89 KB with retrieval off.
Eight excerpts add up to 1 KB to the event that starts a step.
