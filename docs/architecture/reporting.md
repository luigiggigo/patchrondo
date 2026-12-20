[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Execution report and dashboard API (Step 13)

November 21, 2026. `execreport.py` builds one read-only view of a task's
Adaptive Execution, and both the dashboard API and `report.md` use it. It is
pure: the caller passes the saved state and what it read, and nothing there
admits a call, judges progress, counts a window or evaluates the gate. Every
value comes from a saved record or from a function that already decides it:
the execution record (`execution.load`, `BudgetLine.remaining`,
`AttemptRecord.charges`, `call_activity`, `continuation_bound`), the adaptive
record (`adaptive.load`, `threshold_of`, `AdaptiveRecord.streak`) and, through
the app, `core.resume_outlook`.

**Sources.** The execution record keeps only the current step's attempts;
attempts of earlier steps leave it with their step (the task's budget keeps
their charges). They are shown from the history's `attempt_*` and
`continuation_started` events, marked `source: "history"`, with what those
events say and no charges. The record decides wherever both name an attempt.
Events of another task, attempt IDs that are not valid and IDs the record
never gave (at or past `next_attempt`) are left out. `last_error` gives the
pause as the engine saved it: its kind, its message (from the engine, or a
provider's output excerpt, said apart), the budget refusal, the adaptive
ruling and the reconciliation codes.

**Response** (`schema` `patchrondo.execution-report`, `version` 1; fields
are added, never renamed or given another meaning, within a version):

| Field | Holds |
|---|---|
| `task` | ID, title, status, phase, iteration, last save |
| `mode` | `legacy` (no record), `adaptive_disabled`, `adaptive_enabled` (the bound policy says `adaptive`), `unavailable` (the record cannot be used, or is missing while the runs or history show recorded calls) |
| `record` | `state` (`present`, `absent`, `unreadable`, `newer`, `missing`), its schema, the reason it cannot be read; since Step 15B.1 `evidence`, the codes of what shows that a missing record existed (`[]` otherwise) |
| `configured` | The project's `execution` section as it is now: it governs tasks recorded later, never a bound one |
| `policy` | The bound policy: profile, adaptive, checkpoint and native resume, threshold, the profile's limits, the limits written explicitly; `{"bound": false}` for a schema-1 record |
| `current` | Iteration, phase, role, provider, the model and effort the step was frozen with, and the record's current step (status, frozen call limits with their source, attempts, continuations, their bound, the uncertain attempt) |
| `roles` | For the developer and the reviewer: the provider and the last call of a step (ID, iteration, lifecycle, outcome, process, source) |
| `runtime` | Process truth reduced to `activity`, `active` and `can_start` |
| `attempts` | `total`, `from_history` and the last 20, by attempt number |
| `budgets` | Each line of the task's and the step's budgets (limit, charged, unknown charges, remaining, `state`: `available`, `insufficient`, `exhausted`, `unknown_charge`, `unlimited`), the saved refusal of a `budget_exhausted` pause with the engine's message, whether the next call would be admitted, and usage observed apart from charges |
| `continuation` | Whether the bound policy opts in, and the continuation decisions of the history (started or declined, with fixed codes and words) |
| `progress` | `state` (`not_applicable`, `no_window_recorded`, `tracked`, `unavailable`), threshold, count and its basis, the latest window's classification, every window, the window under way, the last verified progress, the last adaptive decision with its recommendation, the checks whose evidence no longer counts; since Step 15A `integrity`, the adaptive record's problem (code, iterations, evidence) |
| `blocker` | The pause: kind, source, provider, message, the attempt that may still run, refusal, reconciliation codes, ruling; since Step 15A the saved `integrity` of an adaptive record's pause, and since Step 15B.1 of a missing execution record (with `attempts`) |
| `verification` | The saved gate's ID, decision and next action; the ledger records of the latest window; stale evidence |
| `actions` | `resume`, `stop`, `diagnose_attempt`, `release_attempt` (CLI only), `open_verification`, `view_logs`, and `amend_budget`, `change_execution_policy` shown as unavailable: each with `available`, `via` and why not; since Step 15A `resume` is unavailable when a run would pause before any agent call (`resume.refuses`) |
| `integrity` | `ok`, `warning` or `error` with coded issues, each saying whether it blocks a release |
| `words` | Fixed English sentences for the codes above |
| `revision` | A digest of the whole view: equal for equal inputs |

Each attempt has its ID and number, `source`, iteration, phase, role,
ordinal, provider, purpose (`step` or `test_draft`), status, `lifecycle`
(`running`, `uncertain`, `answer_received`, `failed`, `not_started`,
`released`, `reconciled`, `unknown`), outcome, failure kind, termination,
`process` (`confirmed`, `running`, `unresolved`, `user_stated`, `unknown`),
whether its effects are unknown, its continuation (mode, the attempt it
followed, how a native resume was chosen), times, limits, usage per unit
(`observed`, `unknown`, `not_applicable`: unknown is never 0, a count of
zero tokens is unknown unless the call started no process, and a Codex
call never has Claude turns), charges with their basis (`observed`,
`turn_limit`, `elapsed`, `timeout`), what it did to the files (`changed`,
`unchanged`, `not_measured`: activity, never progress), whether its session
was kept, and its logs. A reviewer's answer asking for changes is
`answer_received`, never a failed call. An attempt without an end is
`running` only while a run holds the task's lock, `uncertain` otherwise.

**Concealment refused.** A task whose history records `progress_window`
events while its adaptive record is missing has no count to show
(`ADAPTIVE_STATE_MISSING`, `streak: null`), and one whose record lacks
windows the history recorded is not trusted either
(`ADAPTIVE_WINDOWS_MISSING`). At Step 13 both blocked a release, since the
run itself still started the count again from zero (Step 12's limitation);
since Step 15A the report takes every `ADAPTIVE_*` issue from the engine's
own rule (`adaptive.integrity`), the run pauses before any call, and none
blocks a release any more. No second writer of the adaptive record was
added. Before any window was recorded nothing can be concealed:
`no_window_recorded` with a count of 0. A missing execution record of a
task whose runs or history show recorded calls is
`EXECUTION_RECORD_MISSING`, never `legacy`.

**Routes**, all `GET`, behind the session token and the Host check, through
`App` and the existing task lookup (a task is always addressed through its
project): `…/tasks/<id>/execution` (the view),
`…/execution/attempts?offset=&limit=` (a page, limit 1-200) and
`…/execution/attempts/<CX-NNNN>` (one attempt; an ID that is not an attempt
ID is refused before anything is read, an unknown one is 404). A log is
named by the IDs the Logs tab lists and fetched through `…/log`, which
accepts nothing else. A `state.json` that cannot be read now (being
replaced, or not JSON) is 409; a record that cannot be used is answered
with 200 and says so.

**Reading.** One reading of `state.json` (the execution record, the
adaptive record, the history and the pause are in that one atomically
replaced file, through the app's signature cache), the Logs tab's listing,
process truth reduced to `activity`, `active` and `can_start`, the ledger
through the Verification Center's cache for stale evidence, and
`core.resume_outlook`: `_refusal` (the next call's budget refusal, asking a
due continuation at its size as a run started from this process would,
`live` from `providers.simulated`), the predicates of `run_task`'s
idempotent Resume for the execution pauses, and `_record_missing`. No lock
is taken, no checkpoint is written, no environment check, provider,
command or gate runs, the worktree is not fingerprinted, and no transcript,
journal or launch record is read. The activity journal is never a source.
The execution view is not in the live snapshot.

**Privacy.** Never in the view or the report: a PID, a job, a process start
time, a session ID or its `S-` reference (only `session_kept`), a
fingerprint, the settings digest, an absolute path, the launch record, a
prompt or a transcript. Saved messages pass through `sessions.mask` and
`activity.redact` and are bounded; the page must insert them as text.

**report.md.** An "Execution" section from the same view (mode, policy,
integrity issues, budgets, the last 20 attempts, progress and the last
decision); nothing for a task never recorded, whose report keeps the
sections it had. A view that cannot be built is said to be one and never
fails the checkpoint that writes the report.

- Not done here: the Execution Center page (Step 14), settings controls,
  budget amendments, new Stop or process controls, new continuation
  policies, native resume for real providers, Strategy Recovery (Phase 3),
  changes to the gate or to provider permissions.
- Tests: `tests/test_execution_report.py` (records built by hand: legacy,
  no attempts, one attempt, developer and reviewer continuations, earlier
  iterations from the history, foreign and invalid IDs, reconciled,
  released, uncertain and live attempts, budgets exhausted, insufficient and
  with unknown charges, observed and unknown usage, Codex tokens, the bound
  policy and the profile, verified progress, activity, regression, missing,
  older and unreadable adaptive records, corrupt, newer and missing
  execution records, an unreadable history, privacy, paging and 1,800
  attempts, determinism, structure; through `App` with the emulated CLI: a
  stagnation pause read with every starter and writer patched to fail and
  nothing on disk changed, the Logs tab and the Verification Center, the
  budget outlook against a real Resume, a native resume and an evidence
  bundle without the session; through the server: token, Host, malformed
  and foreign references, forged log IDs, an unreadable state, reads while
  checkpoints are replaced). `test_execution` lists the new reader. 16 new
  mutation protections (`report:`, 576 in all).

# Execution Center and execution settings (Step 14)

November 22, 2026. The dashboard shows the Step 13 report and edits the
project's `execution` section. It decides nothing: no admission, sizing,
continuation, count, progress judgement or gate is computed in the page, and
no read starts an agent, takes a lock or writes a record. Only Run and Stop
write, through the task page's existing confirmations and routes.

**Where.** `static/js/views/execution.js`: `executionFeed` (one poller of
`GET …/execution` per task page), `executionPanel` (the Execution tab),
`executionCard` and `executionShown` (the card on the Overview of a task
whose state has an `execution` key or an execution pause), `isExecutionKind`
(the alert on the tab). Words for the report's codes are in
`static/js/tasks.js` (`EXECUTION_MODES`, `LIFECYCLE`, `PROCESS_STATES`,
`SIGNALS`, `BUDGET_STATES`, `BUDGET_UNITS`, `COURSES`, `RECONCILIATION`,
`RESUME_REASONS`, and the exported `CALL_OUTCOMES`, `TERMINATIONS`,
`NOT_CONTINUED`, `WINDOW_CAUSES`, `PAUSE_REASONS`); the report's own
sentences (`view.words`) explain them. `views/task.js` adds the tab, the
card, a `warning` for `runDialog` and the header's use of the report;
`views/settings.js` adds `projectExecution`.

**The tab**, top to bottom: freshness (only when a read failed), integrity
issues with their code and whether they block a release, an overview
(Rondo's mood from `task.runtime`, one sentence, the mode, the iteration and
phase, the pause; four figures: who works now from the attempt the report
calls `running`, the bound policy and what the project says now, the latest
progress classification with the count, whether the next call fits from
`budgets.next_call`; each role's provider and last call), the pause (title
and help of its kind, what PatchRondo established and what remains unknown
from the refusal, the reconciliation finding, the ruling and the attempt's
`effects_unknown`, whether a Resume would start a call from `actions`, the
saved message as text and the codes behind a *Technical details*), the
actions, the budgets (each line of the step and of the task with its own
unit, state, charged and remaining, unknown charges and whether it refuses
the next call; observed usage apart), progress (count and threshold, or
*unknown, not zero* when the report has none, the windows with why each did
or did not count, the last decision with its recommendation, stale
evidence), and the agent calls, then when the view was read.

**Agent calls.** The report's 20 latest attempts plus pages of
`…/execution/attempts?offset=&limit=` loaded on request (indices by attempt
number, which is stable: new attempts only append), merged by ID with the
view's own items taking precedence; a total that shrinks (a replaced state)
drops the pages read before. Keyed rows (`dom.sync`) keep focus and open
rows across updates. The kind of a call comes from `purpose`,
`continuation.mode`, `ordinal` and the history's `resumed`: first call of
the step, a new call after a pause (a Resume or a quota retry, which the
attempt does not tell apart), an automatic continuation as a checkpoint or
a native resume. `source: "history"` is shown as *known from the history,
with limited details*.

**Actions.** Only `view.actions` the backend marks available become
controls. `resume`: the feed reads the view again (`fresh`), and only if it
is still available opens `runDialog`, whose button posts `…/run` once
(`busy`); the backend's refusal is shown as it gave it. `stop`: a button
when available (POSIX), otherwise a visible explanation while a run is
active; `stopRun` asks first. `diagnose_attempt` and `release_attempt`:
the backend's commands as text to copy, the release with its warning and
only when `available_from_cli`. Everything else unavailable is listed with
the backend's reason. When the report says a Resume would return the saved
state, or its integrity is `error`, the Resume of the tab and of the
task's header is not primary and the confirmation shows the integrity
message first; the run is still the backend's to accept.

**Polling.** `executionFeed` reads when the task page fetched a new detail
(the dashboard's change events follow each saved checkpoint), when a view
becomes visible, and every 4 s while `task.runtime.active`; never while no
view is attached or the document is hidden. One request at a time; a
request asked for meanwhile follows it; answers are applied in request
order (each reads the one atomically replaced `state.json`, so a later
request never sees an older state). A failure keeps the last view: 409
says the state is being saved, any other says the page could not reach
PatchRondo, neither is an agent's failure; it is asked again after 0.8 s,
doubling to 30 s. A 404 stops it. `revision` is compared through the
sections' signatures, so an unchanged view redraws nothing. `destroy`
clears its timer and listener.

**Settings.** `App.config_view` gains `execution` (`_execution_settings`):
whether the key is present, the section as saved, its validated values
(defaults from `ExecutionSettings.parse({"enabled": False})` without one),
the limits in effect, the limits written explicitly, the limits of the
three named profiles, the bounds of `no_progress_windows` and of each limit
(`HARD_LIMITS`), and `native_resume_available` (`sessions.VALIDATED_PROVIDERS`,
empty). `App.update_config` accepts `execution` as one whole JSON object,
validated with the rest of the candidate by `validate_config`
(`execution.settings_of`) before the atomic write under `FileMutex`;
nothing is merged from the section saved before. The form starts from the
saved section, changes only what it shows, keeps `native_resume` as
written, removes the custom limits only when a named profile replaces
Custom (the form says so), and leaves every consistency rule to the
backend. A bound task is resolved with `execution.governed(cfg, policy)`,
so a project change reaches only tasks recorded afterwards.

**Privacy.** The page reads no PID, session ID or reference, fingerprint,
path or launch record (the report holds none); `session_kept` is shown as a
yes or no. Saved messages and agent-reported values are inserted as text.

- Not done here: budget amendments, a release from the dashboard, Stop on
  native Windows, native resume for real providers, new continuation
  triggers or policies, Strategy Recovery (Phase 3), changes to the gate.
  The run's restart of a missing adaptive record from zero was the
  release-blocking item for Step 15; Step 15A removed it.
- Tests: `tests/test_execution_center.py` (settings shown with the profiles,
  defaults without a section, a profile and a custom table written whole,
  ten refused sections with nothing written, a task bound to Standard that
  keeps its policy and budget through a project change to Fast and a real
  Resume; each saved state of `tests/execution_fixtures.py` read through
  `App` with every starter and writer patched to fail and nothing on disk
  changed, no session ID or reference answered; every code of the report
  worded in `tasks.js`, the pauses the tab explains equal to
  `execreport.EXECUTION_KINDS`; what `execution.js` may fetch and read).
  The `execution` scenario of `tools/ui_e2e.py` drives a real run with
  Adaptive Execution and the saved states through the real server: legacy
  and not yet recorded tasks, the developer and the reviewer working, a
  completed task, continuations, history, logs, an exhausted budget,
  unknown usage, Codex tokens, stagnation, regression, a missing adaptive
  record, a corrupt record, an uncertain attempt, 35 calls in pages, no
  duplicates, 409, a lost connection, a slow answer, one submission of
  three presses, a Resume the backend refuses, a task changed elsewhere,
  Stop offered and refused on native Windows (offered and carried out since
  Step 15B.2), Settings (a profile saved, a
  bound task unchanged, an inconsistent table refused), keyboard, a
  phone-sized window and both themes. `test_execution` lists `app.py` with
  the configuration's names only (`settings_of`, `ExecutionSettings`,
  `ExecutionLimits`, `PROFILES`, `NO_PROGRESS_WINDOWS`, `HARD_LIMITS`,
  `KEY`). 4 new mutation protections (`center:`, 580 in all).

---

[Next · Adaptive state integrity (Step 15A)](integrity.md)
