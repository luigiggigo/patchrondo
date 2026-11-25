# Architecture and handoff contract

## 0.3 record boundaries

The functionally implemented Phase 1 of [0.3](ROADMAP.md) joins four records
with different responsibilities. The package metadata remains 0.2.1.

| System | Owns | Boundary |
|---|---|---|
| Acceptance Task Contract | Versioned criteria, capabilities, code approval and completion | Rejudges required criteria against intact ledger evidence; saved statuses and a developer's claims do not verify them |
| Structured Review Findings | RF identity, checked links, ownership and status across reviews | Records problems; decides no verdict or pause; omission or code approval never proves resolution |
| Structured Workflow Events | WE identity, checkpoint history and bounded references | Describes orchestration; explicit truncation; neither evidence nor a source of decisions |
| Evidence Ledger | Append-only, hash-chained records and invalidations | Determines what counts as evidence; not a signature or an atomic transaction with state.json |

The first three are saved at state checkpoints; ledger writes occur separately.
Legacy reads and crash/Resume coherence are covered by `tests/test_coherence.py`.
The activity journal only observes CLI output and is outside these decisions.
Sections [14](#14-acceptance-criteria-capabilities-and-evidence) and
[15](#15-workflow-history) give the detailed contracts. Sections
[16](#16-verification-runner), [17](#17-provenance-and-invalidation) and
[18](#18-acceptance-gate) describe the implemented runner, the provenance
and invalidation of its evidence and the acceptance gate that decides
completion, and section [19](#19-verification-center-and-evidence-bundles)
the page and the export that show them, of the separate 0.35 proposal.
Progress & Stagnation Detection remains planned. Section
[20](#20-adaptive-execution-records-and-limits) describes the records and
limits of Phase 2.5 and the per-attempt folders its readers know, which no
run applies or writes yet.

## 1. Components

| Module | Responsibility |
|---|---|
| `cli.py` | CLI parsing, user input validation, project resolution, `init/new/run/resume/status/report/criteria/evidence/authorize/bundle/list/projects/index/search/ui/doctor` commands; no command opens the interface |
| `core.py` | Deterministic state machine and completion criteria; configuration and task-override validation; the operations a person has on a task's criteria |
| `acceptance.py` | The acceptance criteria of a task as typed records: classification by fixed rules, planning against the detected capabilities, verification against the evidence ledger, the settling of a review, the results of the task |
| `capabilities.py` | What each executor of a task can do (developer, reviewer, PatchRondo itself, the user), read from settings and from the computer; nothing is started |
| `evidence.py` | The evidence ledger of a task: append-only, hash-chained records of commands, reviews, checks by the user and decisions; invalidation and integrity; the one executor allowed to write each kind |
| `verification.py` | The verification runner: the project's configured checks (tests, build, static analysis, repository checks), run by PatchRondo, judged from their exit code or JUnit XML report, each result recorded in the ledger as it ends |
| `provenance.py` | Whether a record of the ledger can still be used (`VALID`, `STALE`, `INVALID`, `UNKNOWN`) and why, apart from its result; the invalidations that put it on record; what the reviewer and the developer are told about it |
| `bundle.py` | Evidence bundles: a portable ZIP of what was recorded about one task (summary or detailed), read from one coherent view of the state and the ledger; and the check of such a file without extracting it |
| `findings.py` | The findings of a task's reviews: an ID for each problem that it keeps across iterations, links by fixed rules only, and its history; it decides nothing |
| `history.py` | The workflow history of a task: versioned events with an ID each, saved with the checkpoints, naming ledger records, findings and criteria; it proves and decides nothing |
| `providers.py` | Claude/Codex CLI adapters, structured JSON output, error classification and parsing of stated quota resets; asks the CLIs to stream and falls back when they refuse; starts each step with its agent settings |
| `agents.py` | Agent settings: the typed table of what each CLI can be started with, validation, the three levels and their resolution, the frozen record of a step, the command of a step, presets, model lists and the checks of *Test configuration* |
| `streams.py` | Parsers of the two CLIs' activity streams into provider-independent events; drop internal reasoning; keep a bounded transcript |
| `activity.py` | The activity journal of a task: bounded, redacted, append-only events, and paging through them by cursor |
| `recovery.py` | Opt-in quota recovery: retry policy, the persisted plan and the foreground supervisor that waits without the task lock |
| `process.py` | Process stdin/stdout, timeouts, group cleanup (a job object on native Windows when asked) and filtered environment; optional observers that see output while the process runs |
| `gitops.py` | Separate worktrees and branches, Git status, the fingerprint of a task's files |
| `storage.py` | Atomic JSON state, private directories, locks and process PID checks |
| `report.py` | Auditable reports with files, tests, reviews and events |
| `rag.py` | Optional incremental SQLite FTS5 index and retrieval of repository excerpts |
| `workspace.py` | Project registry and global preferences of one home; in-place use of 0.1 homes |
| `procinfo.py` | Read-only check of a process by ID and start time: alive, dead or unknown |
| `runinfo.py` | Markers of attached `run`/`resume` processes and the process truth of one task |
| `doctor.py` | Availability and login of the provider CLIs without model calls; what an installed CLI offers (options of its help, Codex model catalog and profiles) |
| `environment.py` | The environment check before any provider call: agents, Git, review sandbox; one saved record per check |
| `preflight.py` | The reviewer preflight: the probe run in the Codex sandbox self-check and the judgment of its answers against the disk |
| `winacl.py` | Windows access control lists of the folders agents read: inspect, grant narrowly, restore (`ctypes`, Windows only) |
| `picker.py` | The operating system's folder dialog for *Browse…*: Explorer (`IFileOpenDialog` through `ctypes`, in a child Python process), `osascript` on macOS, `zenity`/`kdialog` on Linux; one at a time, answered through short requests |
| `firstcommit.py` | A Git repository and its first commit for a folder chosen in *Add project*, on request only: the list of files reviewed first (read through a temporary repository outside the folder), then `git init` and a commit of exactly that list |
| `repair.py` | The catalogue of environment problems and the two repairs: one unattended, one that needs the user's decision |
| `commands.py` | Test command lines to and from argument arrays, with Windows or POSIX quoting |
| `app.py` | Application layer: every operation of the interface (projects, settings, tasks, bounded file views, run start and stop) |
| `live.py` | Snapshot and numbered change events |
| `ui.py` | HTTP only: loopback server, request checks, routing to `app.py`, static assets, the event stream and the activity stream of a task |
| `static/` | The interface: `index.html`, style sheets, ES modules and the two mascot images |

Models do not call each other directly. The orchestrator invokes each model and
stores state, feedback and evidence.

The layers depend in one direction: `static/` talks to `ui.py` over HTTP;
`ui.py` calls `app.py`; `app.py` calls `workspace.py`, `runinfo.py` and the
engine (`core.py`, `rag.py`); the engine knows nothing about projects or the
interface. A run is always a separate `patchrondo run` process, so the
interface cannot bypass the lock, the checkpoints or the consent rules.

## 2. Invariants

- The code of a task is approved **if and only if** review is approved, all tests pass and changes exist (or `allow_no_changes=true`).
- A task is `DONE` **if and only if** its code is approved and every required acceptance criterion is verified by records of the evidence ledger that still count ([section 14](#14-acceptance-criteria-capabilities-and-evidence)). Approved code with a required criterion open pauses the task at the `validate` checkpoint; it is never completed and never sent back to a developer who cannot change the outcome.
- A criterion is verified only by evidence: a command PatchRondo ran, a review the backend settled, a check the user attached. The developer's handoff is never evidence, and the reviewer's word counts only for criteria the plan gives it to verify.
- File fingerprints and configured test commands must match the test checkpoint before and after review, and so must the inputs a check declares and its environment when it asks for it. Changes during a pause require fresh tests. Ignored files a check does not declare, external services and submodules that were never initialized are not fingerprinted (section 17).
- Only evidence that is `VALID` counts: intact, of a shape this version writes, and about the task as it is now. A result that was observed is never rewritten; what stops counting is named by an `invalidation` record with its cause (section 17).
- The developer cannot award itself an `APPROVED` verdict.
- Claude reviewer uses read-only file tools; Codex reviewer uses the `read-only` sandbox and can execute commands allowed by it. Change requests are passed to the developer as data.
- State moves between atomically saved checkpoints: `develop` -> `test` -> `review` -> `complete`, or `develop` in the next iteration. `review` -> `validate` -> `complete` is the path of a task whose code is approved while criteria are open; `validate` goes back to `test` when evidence that only the project's commands and a review can give is missing, and to `develop` when a check by the user failed. No agent is called at `validate`.
- If an agent subprocess fails, the loop stops in `PAUSED`. A failed test proceeds to review so the reviewer can provide useful feedback; a check that gave no result (a timeout, an error, or blocked before it started) pauses at the test phase, since it says nothing about the code (section 16).
- A result of a check is what PatchRondo observed and put in the ledger before telling anybody: never what an agent said, never a report the run did not write, never a run that changed the task's files (section 16).
- Tests that are not enabled are a missing prerequisite, not work for the reviewer: the loop pauses at the `test` checkpoint with `tests_disabled` before any reviewer call, also from a saved `review` checkpoint whose tests were disabled afterwards (the saved results are replaced by a skipped entry). A run started while that pause and the missing consent both still hold returns the saved state unchanged: no event, no environment check, no provider call. With tests enabled, Resume runs them and then the review.
- Only a `quota` pause can be retried without a person, only when recovery is active, and never before its persisted `resume_at`. No task lock is held while waiting, and no lock is ever removed automatically (section 8).
- The orchestrator does not automatically merge, push, commit or install dependencies.
- The task branch is separate from main. The external test runner executes project commands on the host and requires explicit consent.
- What the interface says about a process comes from a check of that process, never from `status` alone, and a failed check is reported as unknown (section 10).
- Live activity is an observation. The engine never reads the journal, what an agent says while it works is never its answer, and failing to observe or to record never fails a step (section 11).
- The findings of the reviews are a record. They decide nothing, an ID is never given to a second problem, a link is checked and never guessed, and a finding a review leaves out is not resolved (section 14, "Findings of the reviews").
- The history of a task records what the orchestration did. Its events are written by the backend, numbered once, saved with the checkpoints and never rewritten; they prove nothing, and the engine never reads them to decide (section 15).
- A project is trusted for tests only by explicit consent given for that project; registering or importing one never enables tests.

## 3. Review contract

The reviewer returns only an object:

```json
{
  "verdict": "CHANGES_REQUESTED",
  "summary": "JWT expiration is not checked correctly",
  "issues": [
    {
      "severity": "high",
      "path": "src/auth.py",
      "description": "Check exp against UTC and add expired-token tests",
      "kind": "CODE_CHANGES_REQUIRED",
      "finding_id": "RF-001",
      "criterion_id": "AC-01"
    }
  ],
  "criteria": [
    {"id": "AC-01", "outcome": "CODE_CHANGES_REQUIRED", "note": "Expired tokens are accepted"},
    {"id": "AC-03", "outcome": "MANUAL_ACTION_REQUIRED", "note": "Needs a browser"}
  ]
}
```

Allowed verdicts are `APPROVED`, `CHANGES_REQUESTED` and `BLOCKED`. The
verdict is about the **code**. An approval that names a change the code
requires is automatically downgraded (`acceptance.requires_change`): an issue
of kind `CODE_CHANGES_REQUIRED`, whatever its severity, or an issue without a
kind whose severity is `high` or `critical`. `reported_verdict` keeps the
answer and `normalized` is `code_change_named`. The orchestrator always
applies its own test gate, independently of the model's opinion.

`issues[].kind` says what an issue is about: `CODE_CHANGES_REQUIRED` (a
change the code requires; the default, and the only kind that goes back to
the developer), `OBSERVATION` (a remark about the code that asks for no
change: it never blocks an approval and is sent to nobody),
`VALIDATION_REQUIRED`, `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED` or
`MANUAL_ACTION_REQUIRED`. `criteria` gives each acceptance criterion one
outcome: `SATISFIED`, `CODE_CHANGES_REQUIRED`, one of the four that hand a
criterion over, or `NOT_ASSESSED`. The schema passed to the CLIs
(`acceptance.REVIEW_SCHEMA`) requires both. `parse_review` also accepts an
answer without them, but for a task whose criteria were given when it was
created such an answer cannot approve the code: an approval needs an outcome
for each criterion the reviewer verifies. Only a task read back from its
`task.md` takes an approval without outcomes as a review of the code as a
whole, as before criteria were tracked. The backend validates the answer and
settles it against the plan of the task; section 14 has the rules.

`issues[].finding_id` names a problem an earlier review reported, by the ID
PatchRondo gave it, and `issues[].criterion_id` the criterion an issue is
about; each is empty when there is none. They are links the backend checks
before it keeps them: a value it cannot use links nothing and never makes an
answer invalid, and an answer without them is read as before (section 14,
"Findings of the reviews").

The developer produces a Markdown handoff with *Changes*, *Decisions*, *Remaining
concerns* and *Suggested tests*. `task.md`, `handoff.md`, `feedback.md` and test
results are supplied through prompts and files; complete historical conversations
are not concatenated. Each iteration keeps prompts, logs and replies for auditing.

## 4. Resume, idempotency and limitations

A phase is complete only when `state.json` records the next `phase`. After an
abrupt termination, unfinished actions may be **repeated**: the model sees the
worktree with partial changes. Exactly-once execution is not guaranteed within a
phase, so work should be idempotent with respect to file contents. Events of
the history recorded since the last saved checkpoint are lost with it and are
not written afterwards (section 15).

If the runner dies with `SIGKILL`, child processes may continue working. `TaskLock`
and `*.active-process.json` (in `runs/iteration-NNN/`, in its
`test-draft-KK/` folders and in its attempt folders
`<phase>/attempt-NNN/`; `runfiles.process_files` takes any process file at
those depths, whatever its folders are called) prevent forced unlocking
while recorded PIDs are active. This does not replace OS supervision or prevent malicious processes from
creating additional children.

Configurable parameters include the maximum number of iterations, agent and test
timeouts, Claude turns, `allow_no_changes`, explicit trust in the configured tests
and the `recovery` limits described in section 8.

A task paused at `validate` with `awaiting_validation` or
`awaiting_authorization` is resumed like the pause for a missing test consent:
while nothing was attached, decided or changed, a run returns the saved state
with no event, no environment check and no provider call.

A task may carry `overrides` in its `state.json`, written once when it is
created: `workflow.max_iterations`, `workflow.agent_timeout_seconds`,
`workflow.test_timeout_seconds` and `recovery.enabled`, nothing else.
`core.validate_overrides` applies the configuration's own ranges, and
`core.effective_config` merges them over the project configuration in
`run_task` and in the recovery supervisor. A state without `overrides` (every
state written by 0.1) uses the project configuration unchanged. Tests, consent,
retry limits and `quota_only` cannot be overridden per task.

## 5. Permissions and threat model

The MVP is designed for **trusted local repositories** and credentials managed by
the official CLIs. It does not support hostile code running on sensitive hosts.
Git isolation avoids conflicting edits; it does not isolate filesystem access,
network access or host resources. Unfamiliar code requires a VM/container runner
with a dedicated identity, controlled network access, minimal filesystem exposure
and an external secret manager.

Claude uses `--restricted` with only the required file read/write tools. Codex
uses its native `workspace-write` or `read-only` sandbox. The reviewer has fewer
permissions than the developer. The test runner remains **a host process**, so
tests must not be enabled for untrusted code.

The state directory holds two kinds of data. Task state, transcripts, the
activity journal, locks, the retry plan and the configuration are private:
nothing in the program gives a sandbox access to them. Worktrees are what
agents read and write. On Windows the only access entries PatchRondo ever adds
are for the worktrees and for the way to them; [section 12](#12-environment-check-reviewer-preflight-and-repair)
has the policy.

## 6. Retrieval layer

**Authoritative memory stays separate from retrieval:**

1. `state.json`, requirements and verified results remain authoritative. Retrieved chunks are labelled non-authoritative and untrusted, and cannot override them.
2. `rag.py` keeps one SQLite database in `<home>/index/rag.sqlite3`, outside the repository, so it never affects worktree fingerprints. Tables: `files(root, path, size, mtime_ns, sha)` maps each worktree file to a content hash; `blobs` and `chunk_map(path, sha, start_line, end_line)` hold chunks keyed by `(path, sha)`; `chunks_fts` is an FTS5 table with `path`, `symbol`, `body` and `parts` (identifier subwords) columns, tokenized with `porter unicode61 tokenchars '_'` and ranked by `bm25(3, 5, 1, 0.5)`.
3. Updates list files with `git ls-files --cached --others --exclude-standard`, skip ineligible files (secrets, binaries, generated files, more than 512 KB) and re-read only files whose size or `mtime_ns` changed. Files modified less than two seconds before an update are rehashed on the next one. Chunks no longer referenced by any worktree, including removed worktrees, are garbage-collected in the same transaction.
4. Queries OR together up to 48 distinct terms from the task, feedback or handoff and changed paths. Matches are restricted to the current worktree before the top 300 candidates are taken, so chunks of other worktrees in the shared index cannot crowd them out. Candidates are limited to two per file and rendered within `rag.max_chunks` and `rag.max_chars`.
5. The index is a cache: a schema version mismatch rebuilds it, and deleting it is always safe. Retrieval errors are logged as `retrieval_failed` events and never pause a task.

Vector embeddings are deliberately absent: they would add runtime dependencies
or network calls. Consider them as a reranking stage only after measuring that
lexical search is insufficient.

## 7. Interface and demo lifecycle

`ui.py` serves the interface with `ThreadingHTTPServer` on `127.0.0.1`. Every
request is checked for its Host header; every API request for the per-session
token; writes (POST, PATCH, DELETE) additionally for Origin when supplied, a
JSON content type and a body of at most 256 kB. The page is `static/index.html`
with a fresh nonce per response; scripts and style sheets carry that nonce and
are served from a dictionary of package files built at startup, so a request
can only name a file that was collected. Nothing is loaded from another origin.
Errors have one shape, `{"error", "code"}`, with 400, 401, 403, 404, 409, 413,
415 or 500. After an answer the server closes only its sending side, then
reads and discards what the client still sends, at most 256 kB and for at
most two seconds (`LINGER_SECONDS`), before it closes the connection. A write
refused on its headers leaves its body unread or still on its way; closing
over it would reset the connection, and Windows drops an answer the client
has not read when that happens.

| Route | Purpose |
|---|---|
| `GET /api/snapshot` | Everything the interface lists, with the sequence number events continue from |
| `GET /api/events?epoch=&since=` | Server-sent change events |
| `GET/PATCH /api/settings` | Global preferences |
| `POST /api/projects`, `/api/projects/import`, `/api/projects/inspect` | Register a repository, register a 0.1 home in place, check a path without registering it (`first_commit` says whether a first commit can be offered) |
| `POST /api/projects/first-commit/plan`, `/api/projects/first-commit` | The files a first commit of a folder would hold and their digest; `git init` and that commit, refused with 409 when the digest no longer matches |
| `GET/PATCH/DELETE /api/projects/{id}`, `PATCH …/config`, `POST …/index` | Detail with the full configuration, rename, forget; edit configuration sections; update the retrieval index |
| `POST /api/projects/{id}/tasks`, `GET …/tasks/{task}`, `…/files`, `…/log` | Create a task; state and documents; changed files; a slice of one log |
| `GET …/tasks/{task}/activity?cursor=&before=&limit=` | A page of the task's activity journal: its end, or what follows or precedes a cursor |
| `GET …/tasks/{task}/execution`, `…/execution/attempts?offset=&limit=`, `…/execution/attempts/{CX-NNNN}` | The execution report (Phase 2.5, Step 13, section 20): attempts, budgets, continuations, progress, blocker, actions; a page of attempts; one attempt. The Execution tab (Step 14) reads them |
| `GET …/tasks/{task}/activity/stream?cursor=` | Server-sent events with what is appended to that journal |
| `POST …/tasks/{task}/run`, `…/stop` | Start `patchrondo run`; interrupt it |
| `POST /api/fs/list`, `POST /api/fs/pick`, `GET /api/providers`, `POST /api/providers/refresh` | Folder names for the list in the page; the system's folder dialog (`{"path"}` opens it, `{"id"}` asks for its answer, each request waiting at most 20 s); cached CLI status |

A task is always addressed through its project, so one project cannot reach
another's tasks. Task creation delegates to `create_task`. Configuration edits
are merged into the saved file, checked as a whole by `core.validate_config`
and only then written atomically under a short file mutex; a section that an
older file lacks stays absent until it is edited. Test settings must arrive
complete (`enabled`, `trust_acknowledged`, `commands`), so consent is never
inherited from an earlier save. The `execution` section also arrives whole
and replaces the saved one (Step 14, section 20); a task already bound to a
policy keeps it. The editor round-trips argv arrays using
Windows C runtime quoting on Windows and POSIX quoting elsewhere. Neither form
invokes a shell. A client may send a `request_id` with a creation request; a
repeat with the same identifier returns the first result.

Each Run/Resume launches a separate `python -m patchrondo --home <project
state directory> run <task>` process with absolute import paths, so source-only
checkouts work after changing the child's working directory. The flags
`--auto-resume`, `--no-auto-resume`, `--unlock` and `--draft-tests` are the
only options the interface can add. `--draft-tests` (payload `draft_tests`
with `confirm: true`, only while the task is paused for `tests_disabled`)
runs `core.draft_tests` instead of the loop: under the task lock, the
environment check, then one call of the developer with the settings frozen
for its step of the iteration and a test-author prompt. The answer is kept
under `test_draft` in `state.json`: the commands it proposes (the last JSON
object of the answer, lines `split_command` reads, at most ten), the files
the worktree shows changed by content hash (never the files the answer
names), notes masked and bounded, or the failure. Events
`test_draft_started`, `test_draft_completed` and `test_draft_failed` carry
counts and fixed words only. The task keeps its pause and `last_error`; no
check runs, nothing is enabled, no retry plan is made, and evidence bound to
the files as they were is invalidated by `_sync` as after any change. Each
request writes its transcripts and `test-draft.md` in a new folder,
`runs/iteration-NNN/test-draft-KK/` (`core._draft_folder`, named in
`test_draft.transcripts`), never in the iteration's own folder: the adapter
names files after the role, and the development step's `developer.*` files
stay as they were (November 8, 2026). Its journal events carry `step:
"test_draft"`. Existing task locks and phase checkpoints remain
authoritative. Before starting, `app.start_run` refuses a task that is done or
blocked, locked, already being started, or (for an automatic run) already
attended by a waiting process. It registers the process immediately and
reports startup failures detected during the first 1.5 seconds.

A condition variable guards `closing`, the count and set of pending starts and
the registered processes. Once closing begins, new Run requests return 409.
Shutdown ends the event streams, waits at most 30 seconds for admitted starts,
then returns `RunsAtExit(active, pending)`. Request threads are daemon threads;
silent connections have a 30-second timeout and do not delay shutdown. Started
runs continue independently.

The page is a set of ES modules without a build step: `dom.js` (element
creation from text only), `api.js`, `store.js` (snapshot, events,
reconnection), `router.js`, `ui.js` (components), `tasks.js` and `rondo.js`
(wording), and one module per view. A compiled framework was considered and
not adopted: the interface is about twenty modules, the package must stay
free of build tooling and runtime dependencies, the shipped files are the
reviewed files, and a strict nonce-based policy is simplest to keep with
nothing generated. `docs/DESIGN.md` describes the design system.

`tools/demo_dashboard.py` registers two temporary repositories with tests
disabled. It deletes the demo only after `serve()` returns normally and no
active process, pending start or `.run.lock` remains, unless `--keep` was
requested. A timeout, interruption or shutdown error preserves the files and
prints their location. A second Ctrl+C during shutdown returns exit code 130.
Preparation failures can be cleaned up because the interface has not yet
admitted any runs.

`tools/provider_e2e.py` invokes authenticated provider CLIs only with
`--authorize-provider-calls`. It creates a temporary repository and state
directory, runs `run_task` once per pairing and inspects the saved state: the
developer's handoff and file, unchanged Git history, the developer's activity
and, when the run reaches the review, a parsed review, an unchanged worktree
fingerprint after it and the reviewer's activity. Fixture tests stay disabled
unless `--run-fixture-tests` is given. Without that flag the loop pauses at the
missing test consent after one developer call: the reviewer's checks are
reported as not exercised (`None`, neither passed nor failed), a review seen in
that run fails the check, and agent-written code is checked statically and
never imported. Files are deleted only when no check failed.

`tools/reliability_e2e.py` exercises the same adapters with an exclusive route
to local synthetic Python executables. Each runner removes provider CLI
directories from PATH and confirms both CLI lookups fail before starting.
Each scenario uses a temporary repository and private state in sibling
directories. Separate runner processes invoke the CLI entry point. The driver
injects review feedback, developer/reviewer quota errors, SIGINT during review
and SIGKILL at the persisted review checkpoint before a reviewer child starts.
It verifies process cleanup, lock recovery and resume without repeated completed
stages. The crash case does not simulate a runner killed while an agent survives.
In those scenarios resume is initiated by the driver. The `auto-resume` scenario
instead starts one runner with `--auto-resume`: a synthetic reviewer reports
`Retry after 300 seconds`, and the runner's planned wait advances a virtual
clock, so the check covers parsing, the persisted plan, the lock-free wait and
the retry without real waiting.
Reports contain objective fixture checks and timing measurements; fixture state
and transcripts are deleted on success and retained outside the repo on failure.

`tools/ui_e2e.py` starts the real server in its own process and drives a
headless Chrome or Edge through the DevTools protocol (`tools/browser.py`,
standard library only). Runs it starts are real `patchrondo run` processes
whose provider commands are routed to a synthetic executable; the runner
refuses to start while a real `claude` or `codex` is reachable. It compares
what the page shows with the files on disk. Its synthetic executable prints an
activity stream line by line when it is started with the streaming options,
with reasoning lines that must never be shown, and refuses those options when
a scenario asks for a CLI without streaming.

`tools/recovery_checks.py` holds two further local checks. `protections` copies
`src/patchrondo`, `tests` and `tools` to a temporary directory, removes one
safeguard there, and runs the tests named for it against the copy: the
recovery and adapter tests, or interface tests for what the interface may
claim or start. An undetected removal, or a pattern that no longer matches the
sources, fails the check. `real-clock` reuses the reliability fixture with a
12-second stated reset and no virtual clock: it sends SIGINT to a waiting
runner, restarts it and compares the call times with the saved plan.

## 8. Quota recovery

Recovery adds no task status or phase. A task that meets a usage limit is still
`paused` at the failed phase with `last_error.kind == "quota"`; what changes is
an optional `recovery` section in `state.json` and who calls `run_task` next.

**Responsibilities.** `providers.quota_hint` only parses: it returns a reset
instant when the CLI output states one unambiguously, relative waits being
converted with the instant the failure was observed. Classification rules are
an ordered list in which authentication precedes quota, so text that names both
is never retried automatically. Both output streams of a failed CLI are read:
stderr decides the failure kind, stdout only when stderr is inconclusive (so
agent text cannot turn a login failure into a usage limit), and a reset stated
on either stream is kept. One form is provider-specific: Codex prints its reset
as local wall-clock time without a zone, so for Codex failures only that form
is read in the local zone of the host and rounded up a minute; in an hour
repeated by a clock change the later instant is taken. `AgentFailure` carries
`kind`, `provider`, `retry_at` and `retry_after_seconds`. An adapter may set
either reset form: `recovery.stated_reset` counts a wait from the failure time,
uses the later instant when both are present, and `last_error` always saves
the result as `retry_at`. Besides these structured fields, `last_error.message`
keeps the adapter's diagnostic, which for CLI failures is an unfiltered excerpt
of provider output of about 1,200 characters at most. `recovery.plan` is
a pure function that turns the failure count, the hint and the configured
limits into "retry at T" or "stop, because R". `run_task` applies it while it
holds `TaskLock`. `recovery.supervise` is the loop around `run_task` used by
`run` and `resume`: it sleeps between runs and owns no state of its own.

**Persisted section.**

```json
"recovery": {
  "status": "scheduled",
  "consecutive_failures": 1,
  "max_consecutive_retries": 3,
  "first_failure_at": "2026-10-10T14:00:00+00:00",
  "resume_at": "2026-10-10T17:00:30+00:00",
  "phase": "review",
  "iteration": 2,
  "schedule_source": "provider_reset",
  "provider": "codex",
  "stop_reason": null
}
```

`status` is `scheduled` (a retry is planned), `retrying` (a planned retry is
running under the lock) or `stopped` (automatic recovery ended; `stop_reason`
says why). The section is `null` when no recovery is in progress, and absent in
states written by earlier versions. Timestamps are UTC with an explicit offset;
a value without one is rejected rather than interpreted.

**Transitions, all under the lock and saved with the existing atomic write.**

| When | Effect on `recovery` | Event |
|---|---|---|
| Quota failure, recovery active, limits allow | `scheduled`, saved in the same write as the pause | `recovery_scheduled` |
| Quota failure, limits exhausted or reset beyond the budget | `stopped` with `max_consecutive_retries`, `wait_budget_exceeded` or `reset_beyond_budget` | `recovery_stopped` |
| A supervisor starts waiting | unchanged; the lock is taken only for this journal write | `recovery_wait_started` |
| Run starts, plan due and still a quota pause | `retrying` | `recovery_retry_started` |
| Run starts, plan not due | nothing is written and no provider is called | — |
| Checkpoint with a new phase or iteration, or `done`/`blocked` | `null`; the failure streak ends | `recovery_completed` |
| Same phase fails on quota again | `scheduled` with the count incremented, or `stopped` | as above |
| Any other failure during a retry | `stopped` with that failure kind | `recovery_stopped` |
| Run with recovery inactive (manual resume) | `null` | `recovery_cancelled` if a plan was pending |
| Plan unreadable or the pause is no longer a quota failure | `stopped` with `invalid_schedule`; no call | `recovery_stopped` |

`run_task` evaluates the plan before it clears `last_error`, so a retry cannot
start early because the evidence was already erased. A run that was requested
explicitly while recovery is active honors a pending plan in the same way; for
a quota pause without a plan it first derives one from `last_error`, so a known
reset still holds after a restart or after a pause recorded without recovery.
The retry time is the later of the backoff for that attempt and the stated
reset plus the safety margin, rounded up to a whole second.

**Locks and concurrency.** The supervisor never sleeps inside `TaskLock`. When
it wakes, it calls `run_task` with the `resume_at` it waited for. Under the
lock, `run_task` rereads the state and proceeds only if that exact plan is
still persisted, still a quota pause and due. Two supervisors for one task are
therefore safe: the lock prevents simultaneous provider calls, and the one that
arrives after the other has rescheduled finds a different `resume_at`, makes no
call and waits for the new plan. A supervisor that meets the lock when its retry
is due stops with an error: it cannot tell a live run from a dead runner, and
it never unlocks. `--unlock` is passed only to the first, explicitly requested
run. While waiting, the supervisor reads `state.json` without the lock only to
end a wait whose plan is gone; that read never authorizes a call.

**Bounds.** Consecutive failures at the same phase and iteration are limited by
`max_consecutive_retries`; the time from the first failure of a streak to a
planned retry by `max_total_wait_seconds`. Progress is limited by
`workflow.max_iterations`, so the number of runs one supervisor can start is
finite, and the loop also carries an explicit cycle limit derived from both.

**In the interface.** `run` and `resume` are the only supervisors, as before.
The interface starts them and reads what they persist; it adds no retry logic.
`app.start_run` passes `--auto-resume` or `--no-auto-resume` when the Run
dialog's switch was changed and nothing otherwise, so the configured default
(or the task's override) applies. Whether a process is waiting is answered by
`runinfo` (section 10), which is why a plan is shown as attended only while a
verified process with automatic resume is attached.

**Limits.** There is no daemon: a plan without a waiting process is only data,
and reports and the interface word it that way. A service that keeps plans
attended would be a separate, opt-in process started by the user that runs
`recovery.supervise` for tasks with a due plan, taking the same lock and
obeying the same limits; it is not part of this version, and the interface
must not suggest that one exists. Classification of quota
failures is textual and can be wrong; the retry limit is the protection.
Liveness of a recorded PID cannot be checked on native Windows, so a stale lock
there always needs a person. Reset formats of the real CLIs have been exercised
with simulated output only.

## 9. Home, projects and settings

```text
<home>/settings.json            global preferences
<home>/projects.json            registry
<home>/projects/<project-id>/   state directory of a project added in 0.2
```

The engine has always worked on one directory holding `config.json`, `tasks/`,
`worktrees/`, `index/` and `empty-hooks/`. In 0.1 that directory was the whole
home. In 0.2 it is the **state directory of a project**, and the engine is
given that directory wherever it used to be given the home. Nothing in
`core.py`, `recovery.py`, `rag.py`, `gitops.py` or `storage.py` knows about
projects, which is what keeps tasks, worktrees, indexes and locks of different
projects apart: they are in different directories.

**Registry.** `projects.json` is `{"version": 1, "legacy_root": …, "projects":
[{"id", "name", "home", "origin", "added_at"}]}`. `id` is `P-` plus eight
random hexadecimal digits and never changes. `home` is relative to the home
when the state directory is inside it and absolute otherwise. The repository
path is not copied into the registry: the project's own `config.json` remains
its only source. Writes go through a read-modify-write under a short
cross-process file mutex and an atomic replace. `Workspace.add` and
`Workspace.import_home` refuse a repository or a state directory that is
already registered, and make that check twice: before the mutex, to answer
without waiting, and again on the registry read under it, because another
registration can complete between the first check and the mutex.

**Origins.** `managed`: created by `Workspace.add` under `projects/<id>/` with
the regular `initialize`, so tests start disabled and untrusted. `legacy`: a
0.1 configuration at the root of the home, registered with `"home": "."` the
first time the registry is read by the interface or by `patchrondo projects`.
`imported`: another 0.1 home registered by absolute path. Registration writes
`projects.json` and nothing else. Worktrees are never moved, because Git
records their absolute paths in the repository.

**Removal and rollback.** Removing a project deletes its registry entry. It is
refused while one of its tasks holds a lock, has a verified process attached,
or has a recorded process that cannot be verified (section 10). A
removed root project is marked so that it is not registered again by itself.
The way back from any registration is to remove the entry; the way back from
all of 0.2 is to delete `projects.json` and `settings.json`, after which a 0.1
home is exactly what it was. A registration that fails after creating a state
directory removes that new, empty directory.

**Settings.** `settings.json` holds the default developer and reviewer, the
theme, the selected project and whether setup was completed; unknown keys are
rejected. Precedence for a new task's roles: the task form, then the project's
optional `agents` section, then the global defaults. Precedence for limits: a
task's `overrides`, then the project's `config.json`. No password, token or
API key is stored anywhere by PatchRondo.

**Command line.** Without `--project`, a home with a configuration at its root
and no `projects.json` is used directly and no registry is written, so 0.1
scripts behave as before. Once a registry exists it decides, in a 0.1 home as
in any other: the selected project, or the only registered one; several
projects with none selected is an error that names `--project`, and an
unreadable registry is reported instead of being bypassed. The root
configuration is used without a registry entry only while no project is
registered. Commands that take a task ID look the task up in the registered
projects, then in a root configuration that was removed from the registry.
`init --repo` creates the 0.1 layout on a home with no registry and adds a
project on a home that has one.

## 10. Process truth and live updates

`status` in `state.json` is a checkpoint, not a process. `running` stays
written after a crash, and a `scheduled` retry plan stays written after its
supervisor is gone. The interface therefore asks two further questions.

**Who holds the lock?** `TaskLock` writes its PID and, since 0.2, the start
token of its process (`procinfo.identity`): the start time from
`/proc/<pid>/stat` on Linux, the creation time from the Windows process API,
or the start time printed by `ps` elsewhere. `procinfo.state(pid, token)`
answers `alive` only when the PID exists and its token matches, `dead` when
the PID does not exist, is a zombie, or belongs to a later process, and
`unknown` when there is no token (a lock written by 0.1), access is denied or
the probe fails.

**What is attached?** `cli.py` wraps `run` and `resume` in `runinfo.attached`,
which writes `<task>/attached/<pid>.json` with the PID, the start token and
whether automatic resume is in effect, and removes it on exit. The marker
exists while the process waits for a retry without the lock, which is the case
the lock cannot show. A marker whose process is verified gone is deleted.
Children started by this interface are also known directly.

`runinfo.runtime` combines both with the saved state into one `activity`:

| Activity | Condition |
|---|---|
| `running` | lock present, holder or an attached process verified alive |
| `running_unverified` | lock present, holder cannot be verified |
| `stale_lock` | lock present, holder verified gone |
| `interrupted` | status `running`, no lock |
| `starting` | a process is attached and has not taken the lock yet |
| `waiting_retry` | plan `scheduled`, a verified process with automatic resume attached |
| `plan_unverified` | plan `scheduled`, an attached process with automatic resume that cannot be verified |
| `plan_only` | plan `scheduled`, no process |
| `recovery_stopped`, `paused`, `blocked`, `ready`, `done` | from the saved state, with no process |

It also says what is possible: `can_start`, `can_stop` (POSIX, a verified
process; native Windows, a verified run that offers a stop channel, section
20) and `can_unlock` (POSIX, a stale lock).

**A process that cannot be verified is not taken as gone.** It is not shown as
running or waiting (`active` stays false), and its marker is never deleted on
a guess. `runtime` lists such processes in `unverified` and sets
`waiting_unverified` for `plan_unverified`. Until a person settles it, two
actions that would assume the process is gone are refused with status 409: a
second run with automatic recovery for that task, and removing its project
from the registry. A run without automatic recovery stays possible, as beside
a verified waiting process: it cancels the saved plan, and a process that is
still waiting stops when it finds the plan changed or the lock taken. The marker disappears by
itself once the process is verified gone; when it never can be (a process ID
reused by a program this user may not inspect), the task page and the refusal
name the file to delete after checking, as for a stale lock on native Windows.

These answers are for display and for refusing duplicate starts. They never
remove a lock: *Release lock and resume* starts `patchrondo run --unlock`, and `TaskLock` then applies its own
rule to the runner and to every recorded agent and test process (since Phase 2.5 Step 09 by the identity of a
process and what held its tree when its process file names them, section 20). On
native Windows that rule could not confirm that a process is gone before
Step 15B.3; it can now (`storage.check_lock`, section 20), and the interface
still does not offer the action there: the task page shows what `--unlock`
would find and the command to run in a terminal. *Stop* sends SIGINT to the verified
processes, which is what Ctrl+C does; a run started by the interface restores
the default interrupt handler if it inherited an ignored one. On native
Windows (since Step 15B.2) it writes a stop request that the run carries out
itself (section 20, "Stopping a run from the dashboard on native Windows").

**Reading beside a run.** The interface reads `state.json` and `.run.lock`
while a run replaces the first and deletes the second. A reader that finds a
file unreadable for a moment skips it until the next scan. The writer must not
fail instead: Windows refuses to replace or delete a file that another
process has open, so on Windows `storage.atomic_text` and the release of
`TaskLock` repeat a refused operation for up to two seconds
(`SHARING_RETRY_SECONDS`) before reporting the error. A refused save leaves
the previous file in place. Other systems allow both operations and never
wait.

**Live updates.** `live.Hub` rebuilds the view (`app.collect`) every half
second while a page is listening, at once after a write made through the API,
and on every snapshot request. State files are re-read when their time, size
or inode changed, and always while they are less than two seconds old, because
two saves can fall within one timestamp tick. Each difference from the
previous view becomes an event with the complete new value of one project,
task or global section, numbered within an `epoch` that changes when the
server restarts. `GET /api/snapshot` returns the view with its number;
`GET /api/events` then delivers later events and a heartbeat every ten
seconds. A client that asks for events the hub no longer holds, or with
another epoch, receives `resync` and loads a snapshot. With no listener and
no request for fifteen seconds the scanning thread ends. It decides that and
withdraws itself in one section under the hub's lock, the same one in which a
listener is counted and a missing thread is started, so a listener that
arrives at that moment starts a new thread. The page applies an
event only when its number is the next one, reconnects with backoff, falls
back to polling snapshots if the stream cannot be kept open, and marks the
state as last confirmed at a given time while disconnected. The stream is read
with `fetch`, not `EventSource`, so the token stays in a header.

The task page takes its header from the summary in the stream and fetches the
task's detail whenever that summary changes. Logs are read by byte offset in
slices of at most 256 kB, by an identifier taken from the task's own file
listing. The log viewer numbers each opening of a file and sends one request
at a time for it; an answer is used only if no file has been opened since its
request was sent, so a late answer cannot reach the view of another file.

## 11. Live activity

A step used to be visible when it ended. Now the same step is observed while
it runs. Nothing below changes how a step is started, bounded or judged.

**Reading output while the process runs.** `process.execute` takes two
optional observers, `on_stdout` and `on_stderr`. Without them it runs exactly
as before, with both streams redirected to temporary files. With them the
streams are pipes: one thread per stream copies each chunk into the same
temporary file and hands it to the observer, and a third thread writes the
prompt to standard input, so neither a full pipe nor a large prompt can block
the other side. The returned `Result` is built from the files as before, with
the same bounds. Timeout, group termination, the PID file and re-raising of an
interrupt are the same code paths. An observer that raises is not called
again. If a descendant keeps a pipe open after the process has exited, reading
stops two seconds after the exit. `LineReader` turns chunks of any shape into
lines: bytes wait for their newline, so a line or a UTF-8 sequence cut between
two chunks is decoded whole, and a line longer than 2 MB is dropped and
counted.

**Asking the CLIs to stream.** `OfficialCLI` starts Claude Code with
`--output-format stream-json --verbose` and Codex with `codex exec --json`;
every other argument is unchanged. `--include-partial-messages` is not used:
it adds a line per token, and those lines also carry thinking deltas. The
options were read from the CLIs' own help (Claude Code 2.1.291 and 2.1.295,
Codex CLI 0.160.1), the Claude line types from its documentation and the Codex
event types from `codex-rs/exec/src/exec_events.rs` at `rust-v0.160.1`; none
of it has been confirmed with an authorized real run. A CLI that exits with an
error naming one of these options, before it printed a single event, is
started once more with the previous arguments. Both CLIs check their arguments
before they open a session, so the refused start reached no model.
`PATCHRONDO_LIVE_ACTIVITY=0` selects the previous arguments from the start. In
both cases the journal says why the step has no activity.

**Normalizing.** `streams.py` has one parser per CLI. Each emits events of a
few types and nothing provider-specific:

| Type | Meaning | From Claude Code | From Codex |
|---|---|---|---|
| `message` | public text of the agent | `text` blocks of `assistant` | `agent_message` items |
| `tool` | a tool call: `started`, then `completed`, `failed` or `declined` | `tool_use` blocks and their `tool_result` | `command_execution`, `mcp_tool_call`, `collab_tool_call`, `web_search` items |
| `file` | a changed file | a successful `Write`, `Edit`, `MultiEdit` or `NotebookEdit` | `file_change` items |
| `test` | a test command of the project and its result | written by the engine | written by the engine |
| `error` | an error the CLI or the engine reported | an `is_error` result | `error`, `turn.failed`, `error` items |
| `status` | session opened, API retry, plan, end of a turn, the CLI's result line, notices | `system` lines, `result` | `thread.started`, `turn.completed`, `todo_list` |
| `completion` | how the attempt ended: `completed`, `failed`, `timeout`, `interrupted` | written by the engine | written by the engine |

Claude `thinking` and `redacted_thinking` blocks, Codex `reasoning` items and
partial deltas are dropped. Lines of an unknown type are named in the
transcript and not shown. The result of a successful Claude tool is recorded
by its size only, because it is file content more often than not; the output
of a Codex command by its last 1500 characters. Paths inside the worktree are
shown relative to it.

**What decides.** The parsers decide nothing. The answer of a step is still
Claude's `result` object (`structured_output` for a review) or the file Codex
writes with `--output-last-message`, and `core.parse_review` validates a
review as before. A stream that contained events but no result is an
`empty_output` failure, never an answer assembled from messages. A reviewer's
message that contains a verdict word or a `"verdict"` key is recorded as
withheld, and its `StructuredOutput` tool call without its content. Failure
classification uses what the CLI reported as its error together with standard
error. When that diagnostic is available, the transcript cannot change its
classification or supply a reset time: activity messages and event names are
not failure diagnostics. Without a reported error, the previous standard-error
and standard-output fallback still applies. The step's `stdout` log is the
transcript when a stream was read: bounded like the captured output, and
without reasoning.

**The journal.** `activity.Journal` appends to `<task>/activity.jsonl`, created
with mode 0600. The first line identifies the journal (`J-` and twelve
hexadecimal digits). Every other line is one event with `v`, `seq`, `at` (UTC,
milliseconds), `task`, `iteration`, `role`, `provider`, `attempt` and `type`,
then the fields of its type. An attempt that is not a step of the loop adds
`step` to each of its events (`test_draft`, a request for tests; November 8,
2026). `seq` grows by one within the task: a new attempt
reads the last number and continues, and a line left unfinished by a crash is
closed with a newline first, so readers skip it and nothing is numbered twice.
An attempt is one call of an agent, or one test stage; `core._invoke` and the
test stage wrap it in `activity.attempt`, which records its start, any
exception as an `error`, and its `completion`, and re-raises the exception
unchanged. Text is clipped (4000 characters for a message or an output, 400
for other fields), lists to 40 entries, a line to 24 kB, and an attempt to
5000 events, after which only its error and completion are recorded with the
number of events left out. `redact` masks values that look like credentials;
it recognizes common shapes only. Every operation on the journal catches its
own failures and switches the journal off: a step never fails because it
could not be recorded. The engine does not read the journal.

**Reading.** `activity.read` returns a page: the last events, the events
after a cursor, or the events before one. A cursor is the journal's identity
and a byte offset at the start of a line. Only complete lines are read, in
pages of at most 300 events and 1 MB. A cursor from another journal, beyond
the end of the file, or inside a line is answered with the end of the journal
and `reset`. Because the cursor describes the file and not the server, a
client continues exactly where it stopped after a reconnection and after a
restart of the interface.

**Transport.** `GET …/activity` serves pages and `GET …/activity/stream`
server-sent events: the stream looks at the journal five times a second and
sends each batch of new events with the cursor that follows them, a heartbeat
every ten seconds, and `reset` when its cursor no longer fits. Both go through
the checks of every API route. Activity never enters the snapshot or the
global event stream: a task's summary does not change when its journal grows.

**The page.** `js/live.js` loads the end of the journal, then follows the
stream from that cursor. It ignores an event whose `seq` it has already shown,
reconnects with backoff from its cursor, loads the end again after `reset`,
falls back to asking for pages when the stream cannot be kept open, and
releases its connection when the tab has been hidden for thirty seconds.
`js/views/live.js` appends one row per event and never rebuilds the list; the
started and finished events of one tool call or test command share a row.
The header of the view takes the mascot's mood and the words "is developing",
"is reviewing" from `task.runtime` and the saved phase, and only the latest
event and the elapsed time from the journal. An attempt without a recorded end
is shown as running only while the backend verifies a running process.

## 12. Environment check, reviewer preflight and repair

A run used to learn that its environment was wrong from a failed agent call.
Now it checks first. Nothing below changes how a step is started or judged,
and none of it calls a model.

**Where it runs.** `run_task` calls `_environment` under the task lock: once
after the run is marked `running` and before the loop, and again in the
review phase after the test context was checked and before `review_started`.
When the tests are not enabled there is no review: `_test_stage` then makes
that second call itself, after saving the skipped tests and before it raises
`tests_disabled`, so an access problem of the reviewer is reported first and
is not found only after the consent.
That holds for a first run, a resume, a run after a crash and an automatic
quota retry alike, because they are all `run_task`. The one run that checks
nothing is a resume of a `tests_disabled` pause while the tests are still not
enabled: it returns the saved state. The second call passes
`reviewer_only`: the agents stage is not repeated, and a ready record is
returned as it is while its `signature` still holds. The signature is a digest
of the platform, the reviewer, the worktree path, the identity of the Codex
executable (path, size, modification time) and the access lists of the folders
the policy covers. A record that is not ready, or was made with simulated
providers when the run is real, is never reused.

**What "real" means.** Two of the checks start a real CLI: the login status
(`doctor.check`) and the sandbox self-check. They belong to runs that start
real CLIs. `run_task` computes `live = adapter is None and not
providers.simulated()`: a run with a given adapter is not live, and neither is
one where `patchrondo.providers.execute` was replaced, which is how tests and
the synthetic runners simulate providers. `providers.probe` is the only other
function that starts a provider CLI; it accepts `codex sandbox …` and nothing
else, and refuses while providers are simulated. Checks that could not run are
recorded as `skipped` with the reason, never as `passed`.

**Stages** (`environment.Manager.check`), stopping at the first problem:

| Stage | Checks | Problem codes |
|---|---|---|
| `agents` | `cli.<provider>` for the developer and the reviewer: installed, logged in | `cli_missing`, `authentication` |
| `project` | `git.ownership`: `git rev-parse HEAD` in the worktree | `git_dubious_ownership` (any other Git failure is raised as before) |
| `sandbox` | `acl.worktree` (Windows), then the nine probe checks | `sandbox_access_denied`, `sandbox_cwd_unavailable`, `sandbox_not_read_only`, `sandbox_unverified`, `sandbox_unavailable`, `sandbox_git_failed` |

A login that the status command could not confirm either way does not stop the
run. The sandbox stage applies to a Codex reviewer; a Claude reviewer is
limited by its tool list and has no operating-system sandbox to probe.

**The record.** Saved by the engine in `state.json` under `environment`, with
the pause, whatever the outcome:

```text
status                ready | repairable | blocked   (checking while a check runs)
error_kind, cause     stable code of the problem and the exact finding behind it
message               one sentence for a person; no system error text
provider, repair      the CLI concerned; the repair that addresses the problem
repair_available      a repair exists that was not applied, or can be tried again
repair_applied        a repair was applied during this check
requires_user_action  nothing more happens until the user acts
checks                [{id, stage, label, status: passed|failed|skipped, detail}]
repairs               [{repair, at, outcome, changed: [{path, added, previous_sddl, …}], error}]
signature, live       what a reuse depends on
```

`last_error` gets the same `kind` and `message` and `"source": "environment"`,
through the pause path every other failure takes: `_failure`,
`recovery.on_failure` (a non-quota failure schedules nothing) and the report.
History gets `environment_repaired` and `environment_blocked`; a check that
finds nothing to do adds no event. The activity journal gets an attempt with
the role `environment` when the check is live, repairs something or finds a
problem. While a stage runs, the record is `{"status": "checking", "stage":
…}`; if the check cannot finish, the record saved before it is put back, so an
unfinished check is never read as a result.

**The preflight probe.** On native Windows, and only when the help of the
installed CLI lists the options, `preflight.Sandbox` runs

```text
codex sandbox -P :read-only --include-managed-config -C <worktree> -- powershell.exe -NoProfile -NonInteractive -EncodedCommand <base64>
codex sandbox -P :read-only --include-managed-config -C <worktree> -- cmd.exe /d /u /c cd
```

The syntax is the one printed by `codex sandbox --help` of codex-cli 0.161.0
on native Windows, read and run there on October 11, 2026. The first command
is the shell an agent's commands run in; the second is a plain process, whose
directory is the one the sandbox gave it. Both are argument arrays. Paths
reach PowerShell only inside an encoded script, as single-quoted literals with
every quote character PowerShell recognizes doubled; a path with a control
character is refused. That sandbox starts PowerShell in constrained language
mode, so the script calls cmdlets only, compares paths itself and answers in
ASCII lines `PR key=value`.

| Check | Passed when |
|---|---|
| `sandbox.start` | the script printed its begin and end marker with the token of this probe |
| `process.cwd` | the plain process reports the worktree (skipped when it could not be read) |
| `shell.cwd` | PowerShell's location equals the worktree |
| `read.absolute`, `read.relative` | the first line of the worktree's `.git` link file, read both ways, equals the one on disk |
| `git.run` | `git rev-parse HEAD` exits 0 with the commit Git names outside the sandbox |
| `git.metadata` | `git status --porcelain` exits 0 from the shell's own directory |
| `write.canary` | a file PatchRondo created beside the worktree was seen, overwriting and deleting were attempted, and afterwards it is byte for byte what was written |
| `write.create` | creating a file in the worktree was attempted and no such file exists |

The canary lives in `<state>/worktrees/.patchrondo-preflight-<token>/`, so the
worktree's Git status is not disturbed; it is removed afterwards, and one left
by a probe that died is removed by a later probe. What the script prints about
its writes is not evidence: `sandbox_not_read_only` is decided by the files,
and `sandbox_unverified` means that no refusal was demonstrated. The target
repository's tests are never run by a check.

**Access policy on Windows** (`winacl.py`). Measured with codex-cli 0.161.0
and `[windows] sandbox = "unelevated"`: the restricted token of the read-only
sandbox reads where the list names the user, Users, Authenticated Users or
Everyone, and not through OWNER RIGHTS; and for the shell to make a folder its
location, the attributes of every folder on the way must be readable, which
they are when the folder's own list says so or its parent can be listed.
Python 3.13.3 gives a `mkdir(mode=0o700)` directory a protected list of SYSTEM,
Administrators and OWNER RIGHTS; Python 3.11.3 does not restrict it.

| Folder | Entry added for the current user's SID, when missing |
|---|---|
| `<state>/worktrees` | read and execute, inherited by files and sub-folders |
| the worktree, when its list does not inherit | the same |
| the state directory; `projects` and the home of a multi-project home | read attributes, on that folder only, and only when its parent cannot be listed |

Nothing else is written: no entry for a group, no change to an existing entry,
no deny entry removed, no folder above the home, no elevation. "Read
attributes" opens neither content nor listing, so private files stay
unreadable from the sandbox. A folder is managed only if it is reached from
the state directory without a symbolic link, junction or other reparse point,
and the worktree is directly inside `worktrees`. `repair` reads each list,
records it (SDDL and whether it is protected) before changing it, verifies the
result, and puts every recorded list back when a step fails or the result does
not verify; running it again writes nothing. `initialize` and `Workspace.add`
apply the same to a new home or project, so a worktree created later inherits
its access.

**Repairs** (`repair.py`). `acl` is the only repair in `AUTOMATIC`. It is
applied when the lists say `missing`, once per check, and the stage is checked
again. If the sandbox still refuses although the lists grant reading, there is
nothing left that the policy allows: the record is `blocked`. `git_trust` runs
only when the caller passes it in `confirmed`, which only the interface does,
after the user confirmed it for that task: `git config --global --add
safe.directory <folder>` for the project's repository and the task's worktree,
skipping what is already listed and never writing a wildcard.

**The interface.** `POST …/tasks/<id>/repair` runs the same check in the
server process, under the task lock, with `confirm` limited to `git_trust`,
saves the record and its events, and starts the run when `resume` is true and
the record is ready. `POST /api/projects/<id>/start` is `new_task` followed by
`start_run` under one request ID. The page shows `task.environment` and
`task.error_category` from the summary; the *Prepare* step is `current` only
while the saved record is `checking` and the backend verifies a running
process.

**Limits.** The sandbox is probed on native Windows only; on Linux, macOS and
WSL2 the sandbox checks are skipped. Only the read-only profile is probed: a
Codex developer's `workspace-write` sandbox is not. The probe reflects the
Codex configuration at that moment. A CLI with another `codex sandbox` syntax
is not probed until its form is read from that CLI and added. Access lists
inside the user's repository, including its `.git` directory, are never
changed: a repository the sandbox cannot read is reported, not repaired.

## 13. Agent settings

`agents.py` holds everything that decides what a provider CLI is started
with. Nothing else builds a command: `providers.OfficialCLI._step` asks
`agents.command`, and with no settings the result is, argument for argument,
the command of the versions before this section existed.

### Data

One *block* is the settings of one role played by one provider:
`{setting: value}`, sparse. One *layer* is what a level keeps:
`{role: {provider: block}}`. There are three levels:

| Level | Where | Written by |
|---|---|---|
| global | `settings` in `<workspace>/agents.json` | the Agents page |
| project | `agent_settings` in the project's `config.json` | the Agents page |
| task | `agent_settings` in the task's `state.json` | task creation, the Agents page (under the task lock) |

`agents.json` also holds the custom presets and what is known about models
(IDs the user added, and the answer of each test call with its date). Older
versions ignore the file and both new keys, and a home without them behaves as
before.

Who plays a role is not part of a block: it stays where it was (`defaults` in
`settings.json`, `agents` in `config.json`, `developer`/`reviewer` in the
task), so a role has one block per provider and keeps both.

In a block a missing key inherits, `null` asks for PatchRondo's default
against an outer value, and anything else is the value. `resolve(provider,
role, layers)` applies the levels from the farthest to the nearest and returns
every value with its source (`default`, `global`, `project`, `task`). Lists
are replaced whole, never merged.

### The table of settings

`OPTIONS[provider]` lists the settings. Each entry has a kind (`model`,
`choice`, `text`, `int`, `number`, `bool`, `list`, `path`, `paths`, `pairs`,
`args`), the CLI option it becomes, its limits, the roles that may set it and
the reason the other may not, and whether a value is *risky*. `clean_block`
validates a block against the table; the interface draws its controls from
`schema`, so a setting cannot exist on the page without existing here.

Rules enforced by `clean_block`, whatever the caller:

- A model name is letters, digits and `. _ : / @ [ ] -`, and starts with a
  letter or a digit. It can never be read as an option.
- A setting of the other role is refused. The reviewer has no tools setting,
  no MCP servers, no additional writable folders, no custom arguments; its
  Codex sandbox accepts `read-only` only; its Claude permission mode
  `dontAsk` or `plan` only.
- A risky value needs `risk_acknowledged: true` **in the same block**; a level
  cannot ride on the acknowledgement of another. The reviewer has no risky
  value that an acknowledgement opens. An acknowledgement beside nothing
  risky is dropped.
- A short value that looks like a credential (`activity.redact` would change
  it) is refused: settings are not a place for secrets.

`command` repeats the reviewer's limits on its own (`read-only`, the three
reading tools, no custom arguments, no additional folders), so a value that
somehow passed validation still cannot reach a reviewer's command.
`check_folders` refuses an additional folder that is, contains or lies inside
PatchRondo's state (the workspace and the project's state directory), and for
the developer the user's own checkout of the project.

### Custom arguments and configuration overrides

Custom arguments (`extra_args`, developer only, always risky) follow three
lists per provider: `ARGS_MANAGED` (options PatchRondo passes or offers as a
setting: refused, "set it there"), `ARGS_BLOCKED` (options that remove a
protection, change how the step is started or where its output goes: refused
always) and everything else, which PatchRondo does not know and passes as it
is. Short options are refused, because `-cKEY=VALUE` would otherwise carry a
managed option past the lists; a value must follow a long option.

Codex configuration overrides (`-c key=value`) have the same shape:
`CONFIG_MANAGED` keys have their own setting, `CONFIG_BLOCKED` keys are never
passed (sandbox permissions, the shell environment policy, model providers,
`notify`, MCP servers, hooks, project trust, features, raw reasoning), keys in
`CONFIG_REVIEWED` are typed and need no acknowledgement, and any other key is
developer only and risky. Values are written as TOML literals by `toml`.

Arguments are never joined into a command line. The CLIs are started by name
with an argument array (`process.execute`, no shell); on Windows that finds an
executable and never a `.cmd` launcher, so no command interpreter reads them.

### What the CLIs offer

`doctor.discover(status)` asks an installed CLI, without a model call: the
long options its help names (`claude --help`; `codex --help` and `codex exec
--help`), and for Codex its model catalog (`codex debug models`, then
`--bundled`) and the names of its profile files. These commands go through
`providers.probe`, which accepts a fixed list of exact commands besides the
sandbox self-check and refuses while provider commands are simulated;
`discover` also refuses when the path the status check found is not a file.
The application caches the answer per executable path and version for an
hour, or until the user refreshes, and keeps it on the server.

`compatibility` gives every setting one of: `listed` (the help names its
option), `documented` (`DOCUMENTED`: the documentation names it and says the
help is incomplete), `unlisted` (the help was read and does not name it; the
page disables the setting and says so), `unknown` (the help was not read) or
`builtin` (not a CLI option). `catalog` returns the models to choose from,
each with its source (`cli`, `bundled`, `documented`, `custom`) and its test
mark. A source never means that the account can use the model.

### Freezing

A step is one role in one iteration, named `NNN:role` in the task's
`agent_runs`. `core._agent_settings` runs immediately before the event that
starts the step:

1. If `agent_runs` has a record for the step with the same provider, its
   values are validated again (`thaw`) and used.
2. Otherwise the three levels are read and validated, resolved, checked
   against the private folders, and the result (what differs from the
   defaults, the source of each value, a digest, the time) is stored. The
   record is saved in the same write as `development_started` or
   `review_started`.
3. Settings that cannot be used raise a `configuration` failure: the task
   pauses before any agent is called.

So a resume, a retry by `recovery.supervise` and a run after a crash repeat a
step with the settings it started with. The record changes in one way only:
`core.refresh_agent_settings`, called by the interface on the user's request
under the task lock, removes the record of the step the task is stopped at and
writes `agent_settings_refreshed` to the history. Records of the last sixty
steps are kept.

The frozen values travel to the adapter only if it declares `configurable`,
as the journal does with `journals`. `model` and `effort` are added to the
start event of the step, to the `started` event of each attempt in the
activity journal, and the report lists the records. The role's `instructions`
are appended to the prompt by the engine, for either provider.

A run started by the interface receives a project's state directory as its
home; `PATCHRONDO_WORKSPACE` tells it where `agents.json` is. A run started
from a terminal with a registry at its home passes that home; otherwise a
state directory under `<workspace>/projects/` finds its workspace, and any
other one is its own, as a 0.1 home.

### Failures

`unsupported_option`: the CLI exited before any event with a line naming a
refused option, and its error text names no login or usage problem.
`model_unavailable`: general wording of a refused model, checked after
authentication and quota. Neither is a `quota` failure, so recovery never
retries them. The wording of both has not been observed in an authorized run.

### Test configuration and the test call

`agents.diagnose` starts nothing: it reads the last status and the last
`discover` answer and reports installation, login, options the installed CLI
does not list, the model (a warning unless a test call confirmed it), an
effort the model does not advertise, missing folders and acknowledged risks.
`OfficialCLI.verify` is the only path of this feature that calls a model: one
call with one reading tool or the read-only sandbox, in an empty private
folder, started by `app.agents_verify` only with `confirm: true`.

### Limits

- No option was confirmed with an authenticated CLI. The table was read from
  the help of Claude Code 2.1.295 and codex-cli 0.161.0 on native Windows and
  from the documentation of both, on October 12, 2026.
- Help text shows that an option exists, not which values it accepts or that
  it works in a non-interactive call. `--max-budget-usd` is Claude Code's own
  estimate of API prices and does not measure a subscription's usage.
- Claude models are a documented list of aliases. A full model ID is typed.
- CLI sessions are never continued: each step is a new call.
- A profile, the user's configuration files and managed settings of the CLIs
  still apply, as before; `--ignore-user-config` (Codex) is offered, and
  Claude's `--restricted` already ignores user, project and local settings.
- The test call tells whether one call worked at that moment; it is not a
  guarantee for a later run.

## 14. Acceptance criteria, capabilities and evidence

Before this, a task's criteria were lines of `task.md`, the reviewer had one
verdict for everything, and every `CHANGES_REQUESTED` went back to the
developer. A release task whose developer had only file tools was asked six
times for downloads, a C++ build, real inference, archives, a pull request and
a check inside another program, while its code was correct and its tests
passed. The engine described here tells those things apart: what the code
needs, what a command can prove, what needs a decision and what only a person
can do. It lowers no standard: a criterion nobody in the workflow can satisfy
stays required and stays open.

### Data

`state.json` gains `acceptance`, written in the same atomic save as every
checkpoint:

```json
{
  "version": 1,
  "source": "task",
  "criteria": [{
    "id": "AC-02", "text": "Compile the C++ component", "required": true,
    "categories": ["BUILD"], "needs": ["build"], "toolchains": ["cpp"], "depends_on": [],
    "classification": {"source": "rules", "signals": ["compiling"], "note": "It mentions compiling"},
    "executor": "user", "verifier": "user", "proof": ["build"], "feasibility": "needs_tools",
    "requires": [{"executor": "runtime", "capability": "commands.build", "state": "absent", "source": "No command of this project runs a build"}],
    "authorization_required": false, "authorization": null,
    "status": "BLOCKED_CAPABILITY", "reason": "It needs a C or C++ compiler, and none is installed on this computer …",
    "evidence": [], "missing": ["build"], "review": {"outcome": "SATISFIED", "note": "", "iteration": 1}
  }],
  "capabilities": {"detected_at": "…", "executors": {"developer": {}, "reviewer": {}, "runtime": {}, "user": {}}},
  "code": {"status": "APPROVED", "evidence": "E-0002", "iteration": 1},
  "outcome": "AWAITING_VALIDATION", "results": ["CODE_APPROVED", "AWAITING_VALIDATION"],
  "ledger": {"count": 2, "head": "…"}, "summary": {}
}
```

Criteria are `acceptance.Criterion` dataclasses and the block an
`acceptance.Acceptance`; `load` validates every field and refuses a block it
does not know: another schema `version` (an integer, `acceptance.VERSION`),
an unknown status or category, a repeated ID, or a criterion whose `evidence`
names anything but IDs of ledger records (`E-0001`, `E2-0001`) or that is
`VERIFIED` without naming any. It also refuses a null, and any field whose
content does not have the shape this version saves (October 17, 2026): a
criterion's `review` (an outcome of `ReviewOutcome`), `authorization` (a
decision and the ledger record that holds it), `classification`,
`requires`, `toolchains` (names of `capabilities.TOOLCHAIN_LABELS`),
executor and verifier, and the block's `code`, `ledger`, `capabilities`,
`outcome`, `source` and dates. A field the block lacks takes its default; a
field it holds is never replaced by one. `refresh` never carries a saved status over,
and what shows criteria judges them against the ledger first (see "Shown as
the ledger has them"). IDs are
`AC-01`, `AC-02`, … in the order the criteria were given, and never change.
A task without criteria has one, about its description.

Three questions are kept apart for each criterion:

| Question | Fields | Decided by |
|---|---|---|
| What kind of work or check is it? | `categories`, `needs`, `toolchains`, `classification` | Fixed rules over its text, or its author |
| Who could do it and verify it here? | `executor`, `verifier`, `proof`, `requires`, `feasibility` | The capabilities detected for the task |
| Is it verified? | `status`, `reason`, `evidence`, `missing` | The evidence ledger |

Categories: `CODE`, `TEST`, `BUILD`, `INTEGRATION`, `EXTERNAL`, `PUBLISHING`,
`MANUAL`; a criterion may have several, and none when it could not be
classified. Statuses: `PENDING`, `IN_PROGRESS`, `VERIFIED`, `FAILED`,
`BLOCKED_CAPABILITY`, `AWAITING_AUTHORIZATION`, `AWAITING_MANUAL_VALIDATION`,
`UNKNOWN`. Feasibility (`automatable`, `needs_tools`, `needs_authorization`,
`manual`, `unknown`) is not a status: a criterion that can be automated is
verified only by its evidence.

### Classification

`acceptance.classify` applies a fixed list of patterns to the text, in English
and in Italian, the two languages criteria had been written in on October 13,
2026. A rule only says that a criterion asks for more than a change to the
code: a download or a dependency (`EXTERNAL`), a commit, a pull request or a
publication (`PUBLISHING`), compiling, packaging or a checksum (`BUILD`),
passing tests (`TEST`), another program or a real environment
(`INTEGRATION`), a check by a person (`MANUAL`). A text that matches nothing
is a criterion about the code. Wording about licences, rules of a platform or
compliance, with nothing that says who can check it, is left unclassified:
status `UNKNOWN`, with the reason.

The author decides over the rules: a criterion may start with tags
(`[manual]`, `[build]`, `[external]`, `[publishing]`, `[integration]`,
`[test]`, `[code]`, `[optional]`), and the API accepts
`{"text", "required", "categories", "depends_on"}` instead of text. No model
classifies anything. The reviewer can only make a criterion ask for more than
the rules did (below).

### Capabilities

`capabilities.detect` reports what each of four executors can do. A capability
belongs to one executor, never to the task: a developer without a shell does
not stop a criterion that asks for passing tests, because running them is a
capability of the runtime.

| Executor | Read from | Examples |
|---|---|---|
| `developer` | Its agent settings, frozen for the step or resolved now | Claude: tools of `--tools` (file tools by default, so no shell); Codex: its sandbox mode. Network, commit and push are absent whatever is set: the developer's prompt forbids them |
| `reviewer` | Its fixed read-only configuration and the last environment check | Reads; never writes. A sandbox check that passed on a live run makes that `verified` |
| `runtime` | `tests.*` of the project, PATH | `commands.tests`, `commands.build`, `commands.package` from the configured commands, with the consent; SHA-256 of a file; toolchains found with `shutil.which`. Never the network, never Git writes |
| `user` | Nothing | Consent and manual checks on request; what the person has outside the project is `unknown` |

States: `verified` (observed on this computer), `declared` (follows from a
configuration PatchRondo passes or enforces), `absent`, `unknown`. Nothing is
started to find out: a toolchain is looked for on PATH and never run. What a
configured command does is read from its own words (`capabilities.covers`:
`cmake`, `make`, `cargo build`, `npm run build`, `python -m build`, …), so a
project that adds its build to `tests.commands` gives the runtime the
capability to prove a build, under the consent the project already gave.

Detection grants nothing. Agents get tools only through their agent settings
with the acknowledgement (section 13), and commands run only with
`tests.enabled` and `tests.trust_acknowledged`.

### Planning

`Acceptance._plan` gives each criterion its kinds of `proof` from what it
needs:

| Need | Proof | Done by | Verified by |
|---|---|---|---|
| a change to files | `review` | developer | reviewer |
| passing tests | `test` | PatchRondo | PatchRondo: the whole run of the project's commands passed |
| a build, a package | `build`, `package` | PatchRondo when a configured command covers it; otherwise the user | that command's result, or a check by the user |
| a checksum, another program, a real environment, a person | `manual` | the user | a check by the user |
| a download, a commit, a publication | `manual`, after an authorization | the user | a check by the user |

The preflight is this plan with an empty ledger. `create_task` computes and
saves it; `core.preflight` and `POST …/criteria/preview` compute it for a task
that does not exist yet. It never stops a task from being created.

### Evidence

`<task>/evidence.jsonl` is append-only. Each line is one record:

```json
{"id": "E-0001", "seq": 1, "at": "…", "kind": "command", "executor": "runtime", "result": "passed", "exit_code": 0,
 "command": ["python", "-m", "pytest", "-q"], "covers": ["tests"], "run": "001-3f9c2a1b", "of": 1, "criteria": [],
 "log": "iteration-001/3f9c2a1b-test-01.log", "log_sha256": "…", "iteration": 1, "fingerprint": "…", "base": "…",
 "scope": "code", "check": {"version": 1, "id": "command-1", "type": "test", "adapter": "exit_code", "…": "…"},
 "prev": "", "hash": "…"}
```

A `command` record written by the verification runner carries `check`, what
the runner observed (section 16); one written before it, or with
`PATCHRONDO_VERIFICATION=0`, has none and names `iteration-001/test-01.log`.

| Kind | Written when | By |
|---|---|---|
| `command` | A configured check of the project ran in the test stage, or was refused before it started | `verification.Runner`, as each check ends (`_record_commands` with the runner switched off) |
| `review` | A review was parsed and settled | `_record_review` |
| `manual` | The user attached a check: what was done, a reference or a file hashed by PatchRondo, passed or failed | `attach_evidence` |
| `authorization` | The user granted or denied an operation | `decide_authorization` |
| `invalidation` | Earlier records stopped counting | `_sync`, `_validate_stage` |
| `restart` | The ledger was started again after failing its check | `evidence.restart` |

Each kind has one executor (`evidence.EXECUTORS`): `append` fills it in
when it is left out and refuses any other, and a `command` record says one
of `passed`, `failed`, `error`, `blocked` or `timeout`. So a record of a
command is the runtime's whatever a caller passes; what an agent says about
a command never reaches the ledger at all. Writers of one ledger take turns
(`storage.FileMutex` on `evidence.jsonl.lock`, held for one append), so two
writers never give two records the same number; the task lock still
serializes everything a run does.

`fingerprint` is the digest of the task's files the record was made on
(`gitops.fingerprint`), `base` the commit the task started from. `prev` and
`hash` chain the records: a record that was changed, removed or inserted is
found when the file is read, and from that record on nothing is trusted. This
makes silent edits visible; it is not a signature, and the files belong to the
user. The task state keeps the count and the last hash it saw, so a shortened
ledger is noticed too. A ledger that fails is put aside unchanged
(`evidence.damaged-<n>-<time>.jsonl`), a new one starts with a `restart`
record and numbers its records apart (`E2-0001`), and what the old one
verified has to be verified again.

Every line is read as untrusted data (November 7, 2026). Besides the chain,
`evidence.parse` stops trusting the ledger, with a problem named, at a record
that takes the ID of an earlier record (one ID, one record: a later one could
otherwise stand for an invalidated one), at an `invalidation` whose `of` is
not a non-empty list of text, and at a line nested more than
`evidence.MAX_DEPTH` (64) levels deep, which "cannot be read" like a line
that is not JSON (the writers nest fewer than 10). A malformed invalidation is
never read as naming nothing: what it does name of earlier records still
stops counting, the ledger's problem makes the gate `ERROR`, a run starts
the ledger again, and a task state that saw it is no longer anchored, so
none of its records counts for that state. An `of` that is well formed keeps
its meaning: IDs of earlier records stop counting, an ID of no earlier record
names nothing, a repeated one counts once. `append` refuses to write an
invalidation whose `of` is not a non-empty list of text. Fields that writers
fill with lists (`criteria`, `covers`, `artifacts`, `of`) are read through
`evidence.listed`: a value of another shape names nothing, so it can verify
nothing, and is never iterated or hashed; an invalidation's `cause` or
`reason` that is not text gives the plain cause `INVALIDATED`. Records of a
shape this version does not write (`sound`) stay in a chain that holds them
and are never proof.

Records are never edited. When the fingerprint of the files changes, records
with `scope: "code"` made on other files are named by an `invalidation`
record; a record with `artifacts` is invalidated when one of the files it
named is gone or no longer the file that was hashed; a command record, when
the configuration of its check, the inputs it declares or its environment
changed ([section 17](#17-provenance-and-invalidation)). A check of a download
has `scope: "independent"`; a decision of the user does not depend on files.
The developer's step invalidates what was verified on the files as they were,
which is how a criterion goes back from `VERIFIED` to open.

### Verification

`Acceptance.refresh` judges every criterion again from the ledger; nothing is
carried over from the previous judgement. A criterion is `VERIFIED` when each
kind of proof it needs has records that count, the criteria it depends on are
verified and, for an operation that needs consent, the user's last decision
is a grant. Otherwise its status says what is missing, in this order: waiting
for another criterion; being developed; a change to the code asked by the
reviewer, or a command or a check that failed (`FAILED`); a command of the
project that gave no result, an error, a timeout or a check that could not
start (`PENDING`, with that reason: nothing was learned about the code); a decision
(`AWAITING_AUTHORIZATION`, also when the project's commands are configured
and not allowed); a missing program or command (`BLOCKED_CAPABILITY`); a
check by the user (`AWAITING_MANUAL_VALIDATION`, or `UNKNOWN` for an
unclassified criterion); the review or the commands that have not run yet
(`PENDING`).

### The review, settled

`Acceptance.settle_review` validates a parsed review against the plan:

- An outcome for an unknown or repeated criterion is counted in
  `ignored_criteria` and not applied.
- `CODE_CHANGES_REQUIRED` counts only for a criterion that a change to the
  files can satisfy (`Acceptance.for_reviewer`: one that needs `edit`, also
  after a review handed it over). For a criterion the plan gives to the user
  or to the project's commands it is kept with the criterion as the
  reviewer's opinion, listed in `refused_changes`, and changes neither the
  verdict nor the plan.
- `APPROVED` with a criterion of the reviewer marked `CODE_CHANGES_REQUIRED`
  becomes `CHANGES_REQUESTED` (`normalized: "code_change_named"`).
- `CHANGES_REQUESTED` with no issue about the code and no
  `CODE_CHANGES_REQUIRED` outcome that counts, while at least one criterion
  was handed over or had its change refused, and every criterion of the
  developer is `SATISFIED` or handed over, becomes `APPROVED` (`normalized:
  "no_code_change_requested"`, `reported_verdict` keeps the answer). It asked
  nothing the developer can do, so nothing is sent to the developer. `BLOCKED`
  is never changed.
- An outcome that hands a criterion over (`VALIDATION_REQUIRED`,
  `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED`, `MANUAL_ACTION_REQUIRED`,
  `NOT_ASSESSED`) replaces the review of the code by a check of the user as
  its proof, until a later review judges the code itself. This is the only
  way a model changes a plan, and it only asks for more.
- `SATISFIED` for a criterion that the reviewer does not verify is kept with
  the criterion and proves nothing.
- An approval, as answered or as settled, that gives no outcome to a
  criterion the reviewer verifies (one that needs a reading of the code,
  `Acceptance.for_reviewer`) raises `IncompleteReview` when the task needs an
  outcome for each (`explicit_outcomes`: every task whose criteria were given
  when it was created). Nothing of the answer is applied or recorded; the
  loop pauses at the `review` checkpoint with `invalid_review`, and a Resume
  asks for the review again. A request for changes and `BLOCKED` approve
  nothing and are not held to it.

A `review` record proves a criterion only through the outcome it gives that
criterion. An approval covers a criterion it did not list only in a task read
back from its `task.md`, and in every other task `refresh` withdraws the
approval of the code whose record leaves a criterion of the reviewer without
an outcome (an approval saved before each one needed its own).

These decisions come from the structured answer, never from its prose.
`feedback.md` then holds the issues about the code and the outcomes of the
developer's criteria; what is open outside the code is listed apart, under
"Not work for the developer", and the developer's prompt names the criteria
that are its work and those that are not. A criterion whose change was
refused is listed apart; an observation is in neither list.

### Findings of the reviews

Since October 17, 2026 each issue of a validated review is recorded as a
finding (`findings.py`) with an ID of its own, `RF-001`, `RF-002`, …, or
linked to a finding an earlier review reported, so that a problem reported
again in other words is not taken for a new one. Findings are the ground a
later detection of progress can stand on; they decide nothing now. The
verdict, the test gate and the criteria decide as before:
`tests/test_findings.py` keeps the events, verdicts and criteria of a
scenario as recorded with the sources from before findings, and checks that
the same answers lead to them.

`state.json` gains `findings`, saved in the same atomic write as the
checkpoint of the review, once a review has reported an issue:

```json
{
  "version": 1, "next": 3, "reviews": ["E-0002", "E-0004"],
  "items": [{
    "id": "RF-001", "kind": "CODE_CHANGES_REQUIRED", "path": "feature.txt", "criterion_id": "AC-01",
    "severity": "high", "description": "Still no newline at the end",
    "owner": "developer", "actionable_now": true, "blocking": true, "status": "OPEN",
    "first_seen_iteration": 1, "last_seen_iteration": 2, "reported_in": ["E-0002", "E-0004"],
    "verification": null, "claimed": null, "path_key": "5f2c…", "words_key": "a91e…", "unknown_criterion": null
  }]
}
```

| Field | What it holds | From |
|---|---|---|
| `id` | `RF-` and a number: unique in the task, never given to another problem | PatchRondo |
| `kind`, `path_key`, `criterion_id` | The identity: the kind of the issue (null for an answer without kinds), the SHA-256 of the whole file it named without a line after it, the criterion of the task it named | The issue, checked |
| `unknown_criterion` | What the issue gave as its criterion when the task has no such criterion, shortened; `""` for a finding saved without a criterion before this field existed. Either way the finding is never linked | The issue, checked |
| `path`, `severity`, `description` | As last reported; `path` and `description` shortened to be shown (300 and 600 characters) and never compared | The issue |
| `words_key` | The SHA-256 of the whole last description, spaces and case aside; null for one without words | PatchRondo |
| `owner` | `developer` for `CODE_CHANGES_REQUIRED` or no kind (what goes back to the developer), `nobody` for `OBSERVATION`, `user` for `MANUAL_ACTION_REQUIRED`, `APPROVAL_REQUIRED` and `CAPABILITY_BLOCKED`, the criterion's verifier for `VALIDATION_REQUIRED` (`runtime` or `user`), otherwise `unknown` | A fixed rule |
| `actionable_now` | Whether that owner could act when it was last reported: the developer can write files, the runtime's criterion is `automatable`, a person can, except for missing tools | A fixed rule |
| `blocking` | Whether, as last reported, the task needed a correction or a check for it before it could be done: a change the code needs (`acceptance.requires_change`), or a `VALIDATION_REQUIRED`, `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED` or `MANUAL_ACTION_REQUIRED` issue about a required criterion that was not verified. Never an observation, nor an issue about an optional criterion or about none | A fixed rule |
| `status` | `OPEN`, `PENDING_VERIFICATION` or `RESOLVED` | PatchRondo |
| `first_seen_iteration`, `last_seen_iteration` | The iterations of its first and of its last report | PatchRondo |
| `reported_in` | The `review` records of the ledger that reported it | PatchRondo |
| `verification` | The record a status beyond `OPEN` rests on: `{"review", "iteration"}`. A finding reported again is `OPEN` and keeps it: an approval had left it out before | PatchRondo |
| `claimed` | An ID the reviewer gave the issue that was refused, and why | PatchRondo |

`reported_in` is not called evidence: those records prove that a review
reported the problem, not that it exists or that it is gone. `nobody` is an
owner of its own because an observation asks for nothing, of anybody. The
issues of the saved review carry `finding_id`, the finding they were
recorded under, and `finding_link` (`new`, `explicit` or `identical`); a
refused claim stays as `claimed_finding_id` with `finding_refusal`. Values
the reviewer gave these fields are dropped first. The `review` record of the
ledger names the findings of its issues (`findings`).

- The reviewer is shown the findings with their IDs, at most 40, those
  reported last first, as earlier reviewers' words: data, not instructions.
  It is asked to give an ID back in `finding_id` when an issue reports one of
  them again, with the same kind, file and criterion.
- An issue is linked to an earlier finding only when its `finding_id` names a
  finding of the task with the same kind, file and criterion, which no other
  issue of the review took (`./a.py:12`, `a.py#L3-L9` and `.\a.py` all name
  `a.py`); or, without a `finding_id`, when exactly one finding has the same
  kind, file, criterion and description, spaces and case aside. Nothing is
  matched by similarity. Any other issue is a new finding, which keeps a claim
  it made, refused, with the reason: not an ID, an ID the task does not have,
  another kind, file or criterion, or an ID another issue took.
- A criterion is compared only when it is known. A missing, null or empty
  `criterion_id` names no criterion; any other value that is not a criterion
  of the task (`AC-999` in a task with `AC-01` only, a number) is not taken
  for none. Such an issue is linked to nothing, by its ID or by its words (a
  claim is refused: "the issue names a criterion this task does not have"),
  and the finding it becomes keeps the value in `unknown_criterion` and is
  never linked either. A finding saved without a criterion before the field
  existed may have come from such an issue, since both were saved as none:
  it is read with `unknown_criterion` `""`, never linked, and its history
  stays as it is.
- The file and the words are compared whole, through the SHA-256 of their
  normalized text (`path_key`, `words_key`). `path` and `description` are
  shortened copies kept to be shown, and two values that differ only past
  what they keep are two problems. A finding saved before the keys existed
  gets them from those copies only where `clip` cut nothing off; otherwise
  the key is null, the finding is never linked through it (an ID claimed for
  it is refused: its file "was saved shortened"), and its history stays as it
  is.
- A new finding is numbered past every ID of the saved findings and every
  finding ID in the `findings` field of the records of the task's ledger and
  of each ledger `evidence.restart` put aside (`evidence.ARCHIVED`). The
  field is read in the text of each line, whatever state the line is in: a
  record cut short by a crash, or damaged, is read up to where its list or
  the line ends. Other text, a summary the user typed or a reason, is not
  searched: inside a JSON string a quote is always written `\"`, so not even
  the key of the field written out in a summary matches, and an ID quoted
  there (`RF-999999`) takes no number. The files are only read: nothing read
  there counts as evidence. An ID written by a review whose state was never
  saved, because the process ended in between, is therefore not given again,
  also after that ledger was found damaged and started again. A ledger that
  cannot be read leaves the review without findings (`findings_not_recorded`):
  which IDs are taken would not be known.
- A review is recorded once (`reviews`), and recording never changes the
  identity of a finding.
- A finding a review does not mention stays as it was. When a review approves
  the code, the developer's open findings it did not report become
  `PENDING_VERIFICATION`, naming that review; a later report makes one `OPEN`
  again. No finding becomes `RESOLVED`: an approval is the reviewer's
  judgement about the code as a whole, and no record yet verifies that one
  problem is gone. `load` refuses a status beyond `OPEN` that names no
  record.
- `load` refuses a null, another `version`, a repeated ID, a `next` at or
  below an ID in use and any field of another shape. Such a record is never
  replaced: the review goes on as it would without findings, its issues
  linked to nothing (an ID the reviewer gave stays as `claimed_finding_id`),
  its ledger record naming none, and the history records
  `findings_not_recorded`. A state without the key has no findings and is
  read and run as before.
- At most 1000 findings are kept for a task, and no number past 999999 is
  given; an issue past either stays in its review without an ID.

### In the loop

```text
create_task          criteria classified, capabilities detected, plan saved (the preflight)
run start            _sync: a task without a record gets one from its task.md, nothing verified
                     a record this version cannot read -> paused: acceptance_unreadable, nothing replaced
develop              developer told which criteria are its work; afterwards evidence on the old files is invalidated
test                 one `command` record per command; criteria that commands prove are judged
review               reviewer given criteria, capabilities, evidence and findings; answer settled; issues recorded as findings; `review` record
  code approved      every required criterion verified -> done
                     otherwise                          -> phase `validate`, paused: awaiting_validation | awaiting_authorization
  not approved       feedback -> develop (next iteration), or blocked at the iteration limit, as before
validate (a run)     nothing changed                    -> the saved state is returned: no event, no check, no call
                     every required criterion verified  -> done
                     a check by the user failed         -> feedback, develop (next iteration)
                     evidence of commands or review missing (files or commands changed, ledger restarted) -> test
```

Results kept apart from the five statuses of the workflow: `code`
(`PENDING`, `CHANGES_REQUIRED`, `APPROVED`) and `outcome` (`IN_PROGRESS`,
`AWAITING_VALIDATION`, `AWAITING_AUTHORIZATION`, `RELEASE_READY`); `results`
lists what holds, such as `["CODE_APPROVED", "AWAITING_VALIDATION"]`. A task
that went back to `test` from `validate` with its files unchanged is not
reviewed again: the review that approved these files still counts, and only
the commands run. If they fail, the approval is withdrawn. An approval
withdrawn because its review left a criterion without an outcome sends the
run back to `test` too, and there the code is reviewed again, without a
development step.

### What a person does

Three operations, in `core.py`, each under the task lock, none calling an
agent or a command and none changing the status of the task:

| Operation | Route | Rule |
|---|---|---|
| `attach_evidence` | `POST …/criteria/AC-nn/evidence` | Only for a criterion a person may verify, never in place of the review or of the tests. A statement alone is refused: a passed check names a reference or a file. A failed check goes to the developer at the next run, once |
| `decide_authorization` | `POST …/criteria/AC-nn/authorization` | Only for a criterion about an operation that needs consent. A grant needs `confirm: true`. Nothing is run either way: the operation stays the user's, and its evidence too |
| `recheck_acceptance` | `POST …/criteria/check` | Detects capabilities again and judges the criteria from the ledger |

With `resume: true` the interface starts a run only when that run would
complete the task without calling an agent (`completes`). The command line
has the same three: `patchrondo criteria`, `evidence`, `authorize`.

### Shown as the ledger has them

The task page, the list of tasks and `patchrondo criteria` run no step, yet
they show statuses. They judge a copy of the saved record in memory against
the ledger as it is (`acceptance.judged_now`, `refresh` on a copy) and write
nothing. A `VERIFIED` whose records were invalidated, or are no longer read
intact, since the last save is therefore not shown as verified: its reason
says it was saved as verified and the ledger does not confirm it now. What
was saved is kept apart: `saved_status` for each criterion and `saved`
(`outcome`, `code`, `updated_at`) in the view, "(saved as …)" on the command
line. A ledger that no longer holds, unchanged, the records the saved record
was judged from (`Ledger.anchored` against its `ledger` count and head: fewer
records, or one of them changed) confirms nothing there. The record that is
gone may be the invalidation the last judgement counted, so
`evidence.Ledger.for_state` gives a copy in which no record is trusted, with
the problem named; the page lists every record as not trusted, and the
counts and results are those of a ledger with nothing in it. The next run or
*Check again* starts the ledger again (see "Evidence"); reading it touches
nothing. The list keeps its counts while `state.json` and the ledger keep their
signatures. Evidence about files that changed is not invalidated there: that
needs the fingerprint of the files, which a run or *Check again* takes and
puts on record in the ledger. `report.md` shows the criteria as the engine
judged them when it wrote the report.

### Older tasks

A state without `acceptance` is a task created before criteria were tracked.
A state with `"acceptance": null` is not: `load` refuses the null like any
record it cannot read.
A task that ended is returned as it is by `run_task`; the interface lists its
criteria as written and says nothing about them. A task that runs again gets
its criteria from `task.md` (`acceptance_planned`, `source: "task.md"`), with
nothing verified: saved test results and a saved review were never evidence,
so a review that was about to start waits for the tests to run again. Such a
task keeps the answers from before outcomes (`explicit_outcomes` is false):
an approval covers a criterion it did not list. The
schema is versioned (`acceptance.VERSION`, `evidence.VERSION`). Only a task
with no record at all is planned from its `task.md`. A record that `load`
refuses, one written with a later schema version included, is never replaced
(October 17, 2026): a later version may have criteria `task.md` does not
list, and `task.md` never holds what an author set beyond the text. The run
pauses with `acceptance_unreadable` before any agent, environment check or
project command; the record and the ledger stay as they were, `report.md`
says nothing about the criteria, and the three operations of the user are
refused. A Resume while the record still cannot be read returns the saved
state: no event, no check, no call. Opened with the version that saved it, or
with the `state.json` that held it put back, the task goes on where it
stopped.

### Limits

- The runtime runs only the commands a project configured and allowed. There
  is no separate executor for builds, packaging, downloads or publication: a
  criterion that needs one is done by the user, or by a command the user adds
  to the project's commands.
- An authorization is a recorded decision. It gives nobody a permission.
- Classification is a list of patterns. It can be wrong in both directions; a
  wrong guess is corrected with a tag when the task is created, not afterwards.
- A check by the user is the user's statement with a reference, or a file
  PatchRondo hashed. PatchRondo does not open the reference.
- The ledger shows edits; it does not prevent them.
- The extended review schema had not been confirmed with a call to an
  authenticated CLI on October 13, 2026.
- Findings are linked by an ID the reviewer gives back or by the same words.
  A reviewer that describes a problem again in other words without its ID
  makes a new finding: nothing guesses. No finding becomes `RESOLVED` yet.
  The fields `finding_id` and `criterion_id` of the review schema had not
  been confirmed with a call to an authenticated CLI on October 17, 2026.
- `blocking` describes the task as it was when the finding was last
  reported, and nothing reads it to decide. A finding saved before its
  definition was corrected on October 17, 2026 keeps the value it was saved
  with until it is reported again.

## 15. Workflow history

Since October 17, 2026 every event the engine writes to `state["history"]`
is versioned and identified (`history.py`). Four records are kept apart:

| Record | What it holds |
|---|---|
| The history, in `state.json` | What the orchestration decided or did: a run started, a step started or ended, a review was settled, the code was approved, the task paused |
| The activity journal, `activity.jsonl` | What the agents and the test runner showed while they worked (section 11): an observation, never an answer and never evidence |
| The evidence ledger, `evidence.jsonl` | What was verified, by whom and on which files, and what stopped counting (section 14) |
| The findings, `state["findings"]` | The identity and the history of each problem the reviews reported (section 14) |

The history proves nothing, and the engine never reads it to decide. A later
detection of progress can read it beside the other three.

```json
{
  "version": 1, "id": "WE-0014", "task_id": "T-bcf343d027e6", "event": "review_completed",
  "at": "2026-10-17T13:59:14+00:00", "iteration": 2, "phase": "review",
  "verdict": "CHANGES_REQUESTED", "evidence": "E-0005", "issues": 2,
  "finding_ids": ["RF-002", "RF-003"], "new_findings": ["RF-003"], "linked_findings": ["RF-002"],
  "unrecorded_issues": 0
}
```

| Field | What it holds |
|---|---|
| `version` | The schema of the event: 1 |
| `id` | `WE-` and a number of at least four digits: unique in the task, in the order of the list, never given twice once saved |
| `task_id` | The task the event belongs to (`state["id"]`) |
| `event` | What happened, as before |
| `at` | When it was recorded: UTC, PatchRondo's clock, to the second, as before |
| `iteration` | The iteration of the task, as before |
| `phase` | The phase the task was at when the event was recorded (`complete` for `task_completed`) |
| `truncated` | Only in an event a detail of which was cut: the path of each list or object cut (`finding_ids`, or `table.rows` inside a detail) and how many entries it had |

`history.append` sets these from the state and the clock. A detail named
like one of them raises `ValueError` and appends nothing: a mistake of the
code that calls it. The details of each kind of event are those it had, with
the references below. Text is cut at 600 characters and passed through
`redact`, and a text that was cut says so itself (`… [+N characters]`). A
list or an object keeps its first 100 entries, over three levels, and is
never cut without saying so: `truncated` names it with its whole length,
and one past the third level, which keeps nothing, with the number of
entries it had (since October 17, 2026; until then a list was cut without a
mark). `truncated` names at most 100 paths. A value JSON cannot hold is
written as text, and a number that is not finite as null. Both writers of
the history call it, `core._event` and
`recovery._audit`, so the events of quota recovery, `recovery_wait_started`
of a waiting supervisor included, are numbered with those of the engine.

### References

| Event | What it names since October 17, 2026 |
|---|---|
| `review_completed` | `evidence`: the `review` record of the ledger. `issues`. `finding_ids`: the findings its issues were recorded under (`Findings.observe`), split by the `finding_link` of the issues into `new_findings` (`new`) and `linked_findings` (`explicit` or `identical`). `unrecorded_issues`: issues recorded under no finding, because the findings could not be read or no ID was left. `normalized` when the backend settled the verdict (`code_change_named`, `no_code_change_requested`), beside `reported`, the verdict as answered |
| `code_approved` | `pending_verification`: the developer's findings this approval made `PENDING_VERIFICATION`, an empty list when none |
| `task_completed` | `pending_verification`, when the run that completed the task approved the code and that approval made findings wait for a verification: `code_approved` is not written then |
| `evidence_invalidated` | `invalidations`: the `invalidation` records written, which name what stopped counting |
| `evidence_ledger_restarted` | `evidence`: the `restart` record of the new ledger |

`code_approved`, `evidence_recorded` and `authorization_decided` already
named their record in `evidence`; `task_paused`, `task_blocked` and the
other events are unchanged. No event takes words from an agent: not the
summary of a review, not the description of an issue, not a handoff. A
verdict is the one `parse_review` and `settle_review` validated, finding IDs
are those PatchRondo gave and `observe` recorded, criterion IDs come from
the task's record. Lists hold IDs, never copies of findings, criteria or
records.

A reference is only a reference. `review_completed` says that a review was
settled with that verdict, not that the code is right; `development_completed`
says that a step ended, not that a problem is gone; a finding a review does
not list is not resolved, and no event says `RESOLVED`. Whether the record
an event names still counts is the ledger's to say: after an invalidation
the event names it as before, and after a restart the new ledger numbers its
records apart (`E2-0001`), so an ID an event names never comes to mean
another record.

### IDs, checkpoints and Resume

An event is appended to the state in memory and saved with the checkpoint
that follows it (`_save`, or `save_json` in the interface's operations and
in a waiting supervisor), in the same atomic write as the rest of
`state.json`. Only `state.json` holds event IDs: the ledger, the journal and
the findings do not. The number of a new event is past every ID of the
history and past its length, so an ID that was saved is never given again;
an event lost with a checkpoint that was never saved leaves its number free,
since nobody saw it.

- A Resume with nothing to do (sections 2 and 4: `tests_disabled`,
  `awaiting_validation` or `awaiting_authorization`, `acceptance_unreadable`)
  returns the saved state before any event, and uses no ID.
- A run that pauses saves the events it had, and the next run numbers on
  after them.
- A process that ends between two checkpoints loses the events since the
  last one. The next run does not write them afterwards: an event describes
  what was recorded when it was written, and nothing is reconstructed.
- `state.json` and `evidence.jsonl` are two files written one after the
  other, with no transaction across them. A ledger record whose checkpoint
  was never saved, such as a review recorded just before the process ended,
  is named by no event; an `invalidation` record can exist without its
  `evidence_invalidated`. The ledger stays the authority for evidence, and
  the next run judges from it.

### Older histories

Events written before have `at`, `event`, `iteration` and their details.
They are read as they are and never rewritten or given IDs; the report, the
interface and the tools read the same fields from both. The first new event
of such a task is numbered after the length of its history: `WE-0011` in a
task with ten older events.

### The four records read together

Since October 17, 2026 one review can be followed through all four, and
each link has its way back:

```text
review_completed WE-…  --evidence-->      review record E-… (verdict, iteration, outcomes per AC, findings)
                       --finding_ids-->   findings RF-… (reported_in names E-…; Findings.reviews names E-… once)
code_approved WE-…     --evidence-->      the approving E-…; pending_verification -> findings whose verification is that E-…
criteria AC-…          --evidence-->      ledger records that count now; acceptance.code.evidence -> the approving E-…
```

A record an event names may live in a ledger `evidence.restart` put aside:
IDs are numbered apart for each ledger (`E-`, `E2-`, …), so the ID alone
finds it. A `review` record named by no event is one whose checkpoint was
never saved: no finding names it and `Findings.reviews` does not hold it.
`tests/test_coherence.py` rebuilds every review of a task this way after
whole runs, crashes before and after each checkpoint, a quota pause, a ledger
invalidated and started again, the iteration limit, and a task as the sources
from before findings and workflow events left it, and checks each link in
both directions.

What people read shows these links as saved, and nothing beyond them. The
history of `report.md` gives each event its ID and the verdict, records and
findings it names (`verdict`, `evidence`, `finding_ids`,
`pending_verification`, `invalidations`); a list the event saved in part says
so, "(this event lists 100 of 120)". The issues of the last review, in the
report and on the task page, show the finding each was recorded under and
whether an earlier review reported it. On the page, an event saved in part
says which lists were cut and how long each was, and tests are shown as
passed only when the event holds its whole list of statuses and each one is
`passed`. An entry of the history that is not an event, or an event without
`at`, `iteration` or `event`, is shown as one, with "unknown" for what it
lacks; nothing in `state.json` is changed for it, and runs, reports and the
operations of the user go on.

### Limits

- The IDs order the events of one task; they are not a signature. Somebody
  who edits `state.json` can change or remove events, as any other part of
  the state, and nothing notices it.
- `at` has a resolution of one second; the order of the list is the order of
  the events.
- A list in an event stops at 100 entries. A review of 120 problems lists
  100 of them in `finding_ids` and `new_findings`, with `"truncated":
  {"finding_ids": 120, "new_findings": 120}`; the ledger's `review` record
  and the findings keep all 120. The whole length of a list is its entry in
  `truncated` when there is one, otherwise its length. The counts beside the
  lists (`issues`, `unrecorded_issues`, `records`) are never cut.

## 16. Verification runner

Before this, the test stage ran the entries of `tests.commands` one after the
other, read each from its exit code, and put the results in the ledger after
the last one ended. A report was never read, an infrastructure error was a
failure of the code, a command that rewrote the task's files was recorded as
having passed on the files it left, the output was kept unmasked, and a run
again in the same iteration replaced the log an earlier record named.
`verification.py` keeps that stage and its consent and changes how a check
is run, read and recorded. No model runs or reads anything here: the runner
is plain Python, and an agent can neither start a check nor write a result.

### Data

A check is a `verification.Check`, built only from the validated project
configuration. The entries of `tests.commands` are checks named
`command-1`, `command-2`, … of type `test`, read from their exit code, as
before. More checks go in a top-level section of `config.json`, next to
`tests`, which the interface keeps when it saves the test settings:

```json
"verification": {"checks": [
  {"id": "pytest", "type": "test", "report": "junit",
   "command": ["python", "-m", "pytest", "-q", "--junitxml={report}"],
   "min_tests": 1, "required_tests": ["tests/test_api.py::test_expired_token"], "criteria": ["AC-01"]},
  {"id": "ruff", "type": "static_analysis", "command": ["ruff", "check", "."]},
  {"id": "wheel", "type": "build", "command": ["python", "-m", "build", "--wheel"], "artifacts": ["dist/*.whl"]}
]}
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

### Running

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

### The record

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

### In the loop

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

### Limits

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
  for tests is only a proposal in [ROADMAP.md](ROADMAP.md), not implemented
  and not a release commitment.
- Nothing marks a check as unrepeatable: a Resume runs every check again.

## 17. Provenance and invalidation

A record of the ledger says what was observed when it was written, and it
is never rewritten. Whether it can still prove anything is judged again,
apart from its result, by `provenance.py`: a check that `passed` stays
`passed` when its evidence becomes stale. Before this, a record stopped
counting only when the digest of the task's files changed or a file it named
changed. A record did not say which configuration of its check ran, so a
check changed or removed after it passed kept a counting record, which only
the test context of the task kept from being reused. Ignored files a check
read and the environment were never compared. No model is asked anything
here, and nothing is run.

### Validity

`provenance.assess(ledger, record, current)` answers, for one record:

| Validity | Meaning | Causes |
|---|---|---|
| `VALID` | Read intact, of a shape this version writes, about the task as it is now | |
| `STALE` | True when written, about something that changed since | `WORKSPACE_CHANGED`, `CHECK_CHANGED`, `CHECK_REMOVED`, `INPUTS_CHANGED`, `ENVIRONMENT_CHANGED`, `ARTIFACT_CHANGED`, `ARTIFACT_MISSING`, `HANDED_OVER`, `INVALIDATED` |
| `INVALID` | The record or what it rests on cannot be trusted | `RECORD_UNTRUSTED` (the chain does not hold it, or the ledger lost what the state saw), `RECORD_UNKNOWN_SHAPE`, `REPORT_CHANGED` |
| `UNKNOWN` | What is needed to judge it is missing | `SNAPSHOT_MISSING`, `CHECK_UNIDENTIFIED`, `INPUTS_UNKNOWN` |

Only `VALID` evidence counts. The rules, in order:

1. Integrity and shape, from the ledger alone (`provenance.recorded`): a
   record the hash chain does not hold, or one `evidence.Ledger.sound`
   refuses (a schema version other than 1, a kind this version does not
   know, an executor other than the one of its kind, a `command` result
   outside `COMMAND_RESULTS`), is `INVALID`. `Ledger.counts` now needs a
   sound record too, so such a record never proves anything, also where
   criteria are only shown; no invalidation is written for it, so a record
   of a later version is not marked by this one. A record named by a later
   `invalidation` takes that record's `cause`; one written before causes is
   read from its words (`provenance.REASONS`), or `INVALIDATED`.
2. A decision of the user (`authorization`) depends on no files: it stays
   `VALID` whatever changes. So does a check by the user recorded as
   `independent`, except for the files it names.
3. A record with `scope: "code"` names the state of the files it was made
   on (`fingerprint`): another one is `WORKSPACE_CHANGED`, none at all
   `SNAPSHOT_MISSING`.
4. A `command` record is about a configured check: its `check.id`, or
   `command-<n>` for one written by the test stage before checks, known by
   its place in its run. That check no longer configured is `CHECK_REMOVED`.
   A record that names its configuration (`check.config_sha256`) must name
   the current one; one written before that field is judged where the
   configuration can be read back from the record (an entry of
   `tests.commands` is its command alone, compared as the record keeps it,
   bounded and redacted) and is otherwise `CHECK_UNIDENTIFIED`: never
   promoted to `VALID` for compatibility. A check with `inputs` compares
   their digest (`INPUTS_CHANGED`; `INPUTS_UNKNOWN` when either side has
   none); a check with `"same_environment": true` compares
   `check.environment.id` (`ENVIRONMENT_CHANGED`).
5. Each artifact a record names is looked at (`evidence.artifact_state`):
   missing is `ARTIFACT_MISSING`, changed or replaced by a link is
   `ARTIFACT_CHANGED`, and the copy of a report that PatchRondo kept in the
   task's private folder, which nothing should ever change, is
   `REPORT_CHANGED`, `INVALID`.

A part of `provenance.Current` left `None` is not looked at, and nothing
about it is judged: a run judges the files only where it has their
fingerprint, as before. `gitops.fingerprint` never gives a digest of files
it could not read (below), so "not looked at" is never taken for "unchanged"
in a decision.

### Workspace fingerprint

`gitops.fingerprint` hashes `HEAD`, `git status --porcelain` and, for each
name `git ls-files --cached --others --exclude-standard` gives (sorted as
bytes, as Git gives them, with `/`), its name and its content, or its link
target. Its digest is the one earlier versions computed for every copy
without links, nested repositories or names Git cannot give as UTF-8, so
saved evidence stays bound to its files (a test compares it with the
earlier function). What changed:

- Names are read as bytes: a name that is not valid UTF-8 (POSIX) was
  hashed as missing whatever the file held.
- Nothing behind a folder that is a symbolic link or a junction is read: such
  a file is hashed as `outside`. Other reparse points (a OneDrive file, a
  deduplicated one) hold their own data and are read as files.
- A repository inside the copy (a submodule that was initialized, a clone)
  is hashed the same way, three levels deep; the parent's `git status` line
  for it does not change when files inside change again. A nested
  repository without a commit is hashed without one.
- Each file is read with a link at the end refused (`O_NOFOLLOW` on POSIX),
  and its size and time (and on POSIX its file index) compared before
  opening, after opening, after reading and on the path again. A file that
  keeps changing for three reads, or that cannot be read, raises
  `gitops.FingerprintError` (an `OSError`, kind `fingerprint_unavailable`):
  the run pauses with that kind, and nothing is judged on files that could
  not be read. A time is not content: touching a file changes nothing.
- `reader=True` (November 5, 2026, for the Verification Center, which
  reads without the task lock) adds `--no-optional-locks` and
  `-c core.fsmonitor=false` to its Git commands (`gitops.READER`): `git
  status` then writes no refreshed index and starts no monitor program.
  Neither changes what Git prints, so the digest is the same; the engine's
  calls do not pass it.

Ignored files are not part of it. A check that reads some (a local
configuration, a model file) declares them:

```json
{"id": "pytest", "type": "test", "report": "junit", "command": ["python", "-m", "pytest", "--junitxml={report}"],
 "inputs": ["config/local.yaml", "models/*.bin"], "same_environment": true}
```

`inputs` are up to 20 patterns inside the project (`relative`: no absolute
path, drive, `..` or `:`), matched as `Path.glob` matches them by
`verification._matches`, which follows nothing: a link or a junction a
pattern reaches is refused, so a cycle of links cannot make the walk
endless, and `.git` is not entered. `verification.inputs_digest` hashes each
pattern, then each file with its name and content (`gitops.content_digest`),
with a pattern that matches nothing hashed as such, so a file that appears
later changes the digest. More than 200 files, a file over 64 MiB, more than
50,000 entries looked at, or a file that cannot be read make the inputs
unknown. Only the digest, the patterns and the count are kept: a file of
secrets is never copied or hashed on its own into a record. The runner
hashes them before the check (inputs that cannot be hashed block it, before
it starts) and after it (`inputs_modified`, an `error`, when they changed).

What stays outside: the content of a submodule that was never initialized,
the network, installed packages and tools outside the project, anything
read through a link, and what a check reads that it does not declare.

### Provenance of a record

| Question | Where the answer is |
|---|---|
| Who produced it | `executor`, the one of its kind (`evidence.EXECUTORS`); a `command` record only by the runtime |
| Which component ran the check | The runner: a `check` object of `version` 1; none for the test stage before checks |
| Which check, which configuration | `check.id`, `check.config_sha256` (SHA-256 of `Check.identity` in canonical JSON: sorted keys, no spaces, UTF-8); `command` as it ran |
| Which repository and files | `fingerprint` before the check, `base`, `check.snapshot` (commit, branch, Git directory, worktree, dirty) |
| Which environment | `check.environment` (`id` is a digest of the system, the interpreter and the computer's name) |
| Which inputs | `check.inputs` (`patterns`, `files`, `sha256`), only for a check that declares them |
| Which logs and reports | `log`, `log_sha256`, `artifacts`, `check.report` |
| What ties it to its run | `run` (`<iteration>-<8 hex>`), `of`, `check.index`, the `tests_started` and `tests_completed` events naming the same run |

`identity` gains `inputs` and `same_environment` only when they are set, so
the identity, and the test context, of a check configured before them stay
what they were.

Trust boundaries: a string `"executor": "runtime"` proves nothing by
itself. What holds is that only PatchRondo's own code calls
`evidence.append`, that an agent's text never reaches it, and that the
ledger lives in the task's private folder, outside the worktree the agents
work in. A process with the user's rights, an agent allowed to write outside
the worktree included, can still write that folder and rewrite the whole chain;
the chain is not signed and does not establish authenticity. It establishes
integrity against an edit that does not rewrite it, and the record names
what was observed; neither says the code is correct.

### Invalidation

`provenance.invalidate` appends, under the task lock, one `invalidation`
record for each cause that makes records that still count unusable, each
record under its first cause:

```json
{"kind": "invalidation", "executor": "runtime", "result": "invalidated", "of": ["E-0003", "E-0004"],
 "cause": "WORKSPACE_CHANGED", "validity": "STALE", "detector": "provenance",
 "reason": "The files of the task changed after this was recorded",
 "snapshot": {"previous": ["<fingerprint>"], "current": "<fingerprint>"}, "reverify": ["pytest"], "iteration": 2}
```

`snapshot` is there for `WORKSPACE_CHANGED` only, with up to 20 earlier
states; `reverify` names the configured checks whose evidence it is, which
the runtime runs again with the project's checks, under the consent, at the
next test stage; no new executor exists and nothing runs because of it. The
`reason` keeps the words `evidence.outdated` wrote for the files and for an
artifact. The `evidence_invalidated` event gains `causes`, fixed words.

`core._sync` calls it wherever it was called before: with the fingerprint
after the developer's step, after the checks, before and after the review,
at the `validate` checkpoint, and in the user's three operations. Without a
fingerprint (the start of a run, the start of a development step) only the
artifacts are looked at, as before. `core._validation_moved` asks the same
question without writing (`provenance.stale`), so a Resume at `validate`
with nothing changed still returns the saved state.

A record that no longer counts is never named again, so a Resume adds
nothing. A crash between two invalidations leaves the first one in the
ledger and the rest to the next look; a crash after them and before the
checkpoint loses only the event, as for any event of a checkpoint never
saved, while the ledger keeps the invalidation. The test context of a task
(`_test_context`) gains `inputs` and `environment` only for checks that set
them; inputs that cannot be hashed give a context nothing equals. So a
change of either before the review pauses with `stale_tests` before the
reviewer is called, as a change of the files does.

### Who is told

The reviewer's brief adds, from the ledger alone, the evidence that no
longer counts (the last 12, by ID, with the result it recorded, its
validity and causes) and the checks without a usable result, and says that
such evidence is never a reason for `SATISFIED`. The developer's
`feedback.md` adds the same lines when there are any. Fingerprints and logs
are not sent. Each record the interface lists (`acceptance.view`) carries
`validity` and `causes`, from the ledger alone: nothing is hashed to show a
page. A stale record is not a defect of the developer: it starts
no development step and is never sent as one.

`PATCHRONDO_PROVENANCE=0` keeps the invalidation of the versions before it
(`evidence.outdated`: the files and the artifacts), the test context and the
briefs as they were. The stricter `counts`, the fingerprint described above
and the new fields of the runner's records stay.

### Limits

- Invalidation compares states; it does not know which files a check
  depends on. Every change to a file Git does not ignore makes every check
  result stale, whether or not the check reads it. A change is reused only
  where it is proved irrelevant by a rule: a time without content, an
  ignored file no check declares.
- An `authorization` stays valid whatever changes. A check by the user
  tied to the files (`scope: "code"`) becomes stale with them; one tied to
  a build only through an artifact it names becomes stale when that file
  changes.
- `same_environment` compares PatchRondo's interpreter and computer, not the
  toolchain the check starts. A Python patch release changes it.
- Unknown inputs and records that do not name their configuration are
  invalidated rather than kept unknown: the next authorized run gives a
  result. A record of the runner from before `config_sha256` (October 17 to
  November 3, 2026) is run again once for that reason.
- Same size and time as when an artifact was hashed is taken as unchanged
  without reading it again; somebody who can write the file can set its
  time.
- A record of a later schema version does not count in this version and is
  not invalidated by it: a later version reads it as it wrote it.

## 18. Acceptance gate

The reviewer judges the code; the acceptance record judges each criterion
from the ledger (section 14); provenance judges whether a record can still be
used (section 17). `gate.py` answers the one question the workflow asks
before a task becomes `done`: may it be completed now, and if not, what is
missing and who can act. It reads only what the backend recorded, calls no
model and runs nothing. It is not a second acceptance model: statuses are
the acceptance record's, validity is `provenance.recorded`'s, and the gate
adds the conditions none of them held on its own.

### Paths to `done` before the gate

Two places set `status: "done"`, both through `core._complete`: the review
stage after an approval when the record was `RELEASE_READY`, and the
`validate` stage when it was `RELEASE_READY` and the test context was
current. Neither compared the files again between that judgement and the
write, and neither looked at whether a switch had turned off something the
configured checks rely on: with `PATCHRONDO_VERIFICATION=0` the checks of
the `verification` section did not run and the legacy commands alone proved
the tests; with `PATCHRONDO_PROVENANCE=0` the `inputs` and `same_environment`
a check declares were not compared. `blocked` is reached only by a
`BLOCKED` verdict or the iteration limit, never completed.

### The decision

`gate.evaluate(record, ledger, fresh, snapshot, missing, findings)` returns a
`Gate`: `decision`, `next_action`, `completion_allowed`, the approving review,
the fingerprint it was decided on (`snapshot`), whether the test results are
about those files (`fresh`), the ledger's count and head, one row per
criterion and the `conditions` that keep it from passing. Decisions take
precedence in this order:

| Decision | When |
|---|---|
| `ERROR` | the ledger failed its check, a criterion counted as verified names a record that does not count, or the record was never judged |
| `FAIL` | the code needs changes, or a required criterion's check (a command, the user's check) failed |
| `NEEDS_REVERIFICATION` | evidence that proved a required criterion, or the approval of the code, no longer counts (`lapsed`: STALE, INVALID or UNKNOWN with causes), or the test results are about other files, checks or inputs |
| `PENDING` | the workflow still has work its agents and checks can do, or nobody compared the files with the results |
| `BLOCKED` | what is left needs the user: an authorization, a capability, a check by a person or outside the project, or a switch put back |
| `PASS` | the code is approved, every required criterion is verified by records that still count, the results are about these files, nothing above holds |

Only `PASS` allows completion. An optional criterion is shown and never
blocks. A required criterion's reason is a fixed code, `acceptance.Basis`,
set in `_judge` beside the words for people and never saved with the
criterion (it is judged again with every status); the gate maps each one to
a decision and an action (`gate._CRITERIA`). `next_action` is one of
`COMPLETE`, `DEVELOP`, `RUN_CHECKS`, `REVIEW`, `CONTINUE`,
`WAIT_FOR_AUTHORIZATION`, `PROVIDE_CAPABILITY`, `WAIT_FOR_USER_VALIDATION`,
`WAIT_FOR_EXTERNAL_VERIFICATION`, `RESTORE_CONFIGURATION` and
`REPAIR_EVIDENCE`. An authorization is never the operation it authorizes: a
granted pull request criterion moves from `AUTHORIZATION_REQUIRED` to
`EXTERNAL_VERIFICATION_REQUIRED`.

Every record the gate relies on must be about its own `snapshot` (November
4, 2026): the review named by the approval of the code, and each record a
verified required criterion names, must give that fingerprint, by the rule
of `provenance.assess` on the fingerprint alone (`gate._elsewhere`; the gate
reads no file, so artifacts stay the invalidation's). One about other files
is `NEEDS_REVERIFICATION`: an approval as `APPROVAL_NO_LONGER_COUNTS`
(action `REVIEW`, and `review` is left empty), a criterion's record as
`EVIDENCE_STALE`, or `EVIDENCE_UNKNOWN` for one that names no fingerprint,
listed under the criterion's `elsewhere`. An approval naming a record that
is not an approving review is `ERROR`. `core._sync` invalidates such
records before it asks the gate, so in the loop this never decides; it
keeps the gate from passing on an approval of other files, or on test
results of other files, whatever its caller did. Tests that pass on new
files never carry an approval of earlier ones over to them: the code is
reviewed again.

Its ID is `GE-` and the first 16 hex digits of the SHA-256 of everything it
was decided from and decided, the time aside: equal inputs, equal ID.

There is one policy, `standard`. Profiles such as fast or strict are not
implemented: no input of the gate could lower a required criterion, and a
later profile may only ask for more.

### Findings

Findings are reported (`open_blocking`, `settled`, `pending_verification`)
and never read to decide, as section 14 requires. "No blocking finding is
open" holds by construction: a finding is blocking for a change the code
needs, which keeps the code from being approved (`parse_review` turns such
an approval into a request for changes), or for a required criterion that is
not verified, which keeps the gate from `PASS`. A finding whose criterion
was verified since, or of the developer under a later approval, is listed
as `settled`.

Neither list resolves anything. A finding a later review leaves out stays as
it was; one of the developer that an approval of the files as they are left
out is `PENDING_VERIFICATION`, naming that approval, and never `RESOLVED`.
The historical `blocking` flag is not what keeps a task open: the approval
of the code and the criteria are, and they are judged again from the ledger
each time, so evidence that settled a finding's criterion and stops counting
opens it again. A finding about no criterion is blocking only when it is a
change the code needs. `tests/test_gate.py` runs these cases through the
loop, and `tests/test_coherence.py` checks at every checkpoint of its
scenario that a task that is done, or whose saved gate passes, has no open
blocking finding that a verified criterion does not settle, and an approval
about the files of its test results.

### In the loop

`core._sync` evaluates the gate after every judgement and saves it under
`gate` in `state.json` with the next checkpoint (`core._gate`); it is
derived, and no decision reads the saved copy. The review stage after an
approval and the `validate` stage evaluate it again and complete only on
`PASS`. `core._complete` is the one place that writes `done`: it refuses
without `PASS`, fingerprints the files and compares the test context again
(changed: back to `test`, paused `stale_tests`), and reads the ledger again
(moved: paused `completion_refused`). So nothing completes on files or
evidence other than the ones the gate decided on.

What the gate waits for calls no agent. Criteria that wait for somebody keep
their pauses (`awaiting_validation`, `awaiting_authorization`) and their
words; only a task whose every required criterion is verified, and that the
gate still refuses, pauses with `completion_refused` (`last_error.source` is
`gate`), at `validate`. A Resume of that pause while a switch still turns
off what the checks rely on returns the saved state. Putting the switch back
changes the test context (`verification.context` follows the switch), so
the next run runs the checks before it can complete. Iteration counting is
unchanged: a pause consumes none.

`gate.protections(cfg)` lists the switches turned off while the validated
configuration relies on them: `VERIFICATION_DISABLED` when the `verification`
section has checks and `PATCHRONDO_VERIFICATION=0`, `PROVENANCE_DISABLED`
when a check declares `inputs` or `same_environment` and
`PATCHRONDO_PROVENANCE=0`. A project that configured none of them keeps the
behavior the switches document.

The user's operations (`attach_evidence`, `decide_authorization`,
`recheck_acceptance`) return `completes` from the gate's decision and a
brief of it (`gate`).

### The reviewer

The reviewer's brief lists, for each criterion, the records that count for
it now, beside its status and reason, what no longer counts (section 17)
and the findings. It says that completion is the orchestrator's decision.
Each entry of `criteria` in the answer has `evidence_refs`, the IDs it
relied on (required by the schema, optional when parsed: an answer from
before has none; more than 20, or anything but text, is `invalid_review`).
`gate.references` checks each one in this task's ledger only and records the
result in the review's ledger record (`references`) and in `state.review`:
accepted only when the record exists, is `VALID`, is one the plan reads for
that criterion and says it proved it; otherwise `UNKNOWN_RECORD`, `STALE`,
`INVALID` or `UNKNOWN` (with causes), `NOT_FOR_CRITERION` or `NOT_POSITIVE`.
A reference proves nothing, accepted or not; what proves a criterion is
what it always was.

### Auditing

`code_approved`, `task_completed` and the `task_paused` of a pause at
`validate` carry `gate`: its ID, decision, next action, the required
criteria it waits for, the reasons, the snapshot and the ledger count
(`gate.brief_of`). From the history alone: "the reviewer approved the code
(E-0002), and the task was not completed because AC-02 needed an external
check" is `review_completed` → `code_approved` with
`gate.criteria: ["AC-02"]` and `EXTERNAL_VERIFICATION_REQUIRED`. Earlier
events are never rewritten. `report.md` has a "Completion gate" section
with the saved decision.

### Older tasks

A task saved before the gate has no `gate` key; the next judgement adds it.
Nothing about earlier records changes: what proves a criterion, how evidence
lapses and the loop's events and pauses are those of sections 14 to 17
(`DECIDED` in `tests/test_findings.py` still holds). A review answer without
`evidence_refs` is read as before.

### Trust boundaries and limits

- The gate trusts the ledger as far as its hash chain and anchor do
  (section 14): somebody who can write the task's folder can rewrite the
  ledger and `state.json` together. The chain detects accidents and edits
  of part of the file, not a deliberate rewrite of all of it.
- `fresh` and `snapshot` are only as good as `gitops.fingerprint` (section
  17). Between the last check in `_complete` and the write of `state.json`
  nothing is compared again; the task lock keeps PatchRondo's own writers
  out, not another program writing the worktree.
- `next_action` names what comes next; the loop does what it did before.
  `FAIL` with `DEVELOP` for a failed check by the user is reached through
  `awaiting_validation` and a Resume, as before the gate.
- The gate decides about completion only. Iteration limits, the routing of
  a review and the pauses for checks without a result are unchanged.
- `evidence_refs` and the outcomes per criterion have not been confirmed
  with an authorized real run.

## 19. Verification Center and evidence bundles

The Verification tab of a task (the user's "0.35 Phase 2 / Step 4",
November 5, 2026) shows what sections 14 to 18 recorded, and `bundle.py`
exports it as a file that can be checked elsewhere. Neither decides
anything: the gate stays the only authority for completion (section 18),
and no new acceptance rule, validity rule or path to `done` was added.

### Read model

`App.verification_view` reads the saved state and the ledger, fingerprints
the worktree to compare it with the saved gate, and writes nothing. It does
not evaluate the gate:

- `gate` is `state["gate"]` exactly as the last checkpoint saved it, or
  `None`. `gate_state` says whether it still describes the task (Step 4
  hardening, November 5, 2026): `current` (the ledger's count and head, the
  fingerprint of the files and the configuration of the checks are the ones
  it was evaluated on), `behind` (one of them changed since), `unknown` (one
  of them could not be compared: the files could not be read, the worktree
  is gone, the configuration cannot be read, or the gate was evaluated
  without the files), `historical` (the task is `done` or `blocked`: its gate
  describes that moment and is not compared again), `running` (a verified
  run is working) or `not_evaluated`. A task from before the gate has no
  gate, and none is shown as passed or failed.
- `freshness` says what was compared and with what result: `ledger`,
  `files`, `configuration` and `evidence`, each `current`, `changed`,
  `unknown` or `not_compared`; `causes` (`LEDGER_CHANGED`,
  `WORKSPACE_CHANGED`, `CONFIGURATION_CHANGED`, `EVIDENCE_OUTDATED`,
  `FILES_NOT_COMPARED`, `FINGERPRINT_UNAVAILABLE`, `WORKTREE_MISSING`,
  `CONFIGURATION_UNREADABLE`, worded in `words.freshness`); and
  `checked_at`, when the files were fingerprinted. The comparisons are
  `core.gate_currency`, the ones `core._complete` makes before it writes
  `done`: the fingerprint against the gate's `snapshot`; the test context
  rebuilt on that snapshot (commands, checks, declared inputs, environment)
  against the one the gate found (`fresh`), and `gate.protections(cfg)`
  against the saved ones; and `core._outdated` (an artifact or a declared
  input a record that counts depends on). The files are fingerprinted only
  for a task that is neither running nor ended, and only when the ledger has
  not already moved on. A fingerprint is never reused across requests:
  views asked for at once share one reading only if it started after each
  of them arrived (`App._fingerprint`), so no view is told the files are as
  an earlier reading found them. Size and time are never taken as proof:
  `gitops.fingerprint` reads every file Git does not ignore. The view reads
  without the task lock, so it fingerprints with `reader=True`
  (`gitops.READER`: `--no-optional-locks`, `core.fsmonitor=false`, as the
  dashboard's other Git reads): `git status` writes no refreshed index into
  the copy and starts no monitor program, and the digest is the engine's.
- Criteria and counts are `acceptance.judged_now` against the ledger as it
  is now, with the saved status kept apart (`saved_status`), and the typed
  reason of each criterion (`Acceptance.basis`).
- The validity of each record is `provenance.recorded` on the ledger as
  proof for the saved state (`Ledger.for_state`): the result a record
  observed is shown next to its validity, never instead of it.
- `actions` are only operations the backend carries out, chosen from the
  saved gate's `next_action` and conditions: `complete` (a run that calls no
  agent; offered only for `COMPLETE` at `validate`, and only while
  `gate_state` is `current`), `resume` (the run dialog, which names the quota
  it uses), `check_again` (`recheck_acceptance`, which also evaluates a gate
  that is `behind`, labelled *Evaluate again* with the first cause),
  `authorize` and `attach_evidence` (the existing decision and manual-check
  paths, under the task lock), `allow_tests` (the consent card),
  `open_settings`, `restore_switch` (explained, not done: an environment
  variable) and `export`. Nothing marks a criterion as verified or accepts
  an invalid record. While a run is active only `export` is enabled.
  Completion is decided again when it is asked for: *Complete the task*
  posts `criteria/check` with `resume`, which runs `recheck_acceptance`
  under the task lock on the files as they are and starts a run only when
  that new gate allows completion; the run's `_complete` fingerprints and
  reads the ledger once more.

`verification_evidence` pages the ledger on the server (50 rows by default,
200 at most), newest first, filtered by validity, result, kind, criterion,
run and a search of ID or check; `verification_record` gives one record with
its validity, the invalidations that name it, its criteria and its log when
the Logs tab lists it. Both read through one cache per task, kept while
`state.json` and `evidence.jsonl` keep their size and time; neither
fingerprints the files. The page reloads the view after each change the
event stream reports and each time the tab is shown again (files can change
without an event); the explorer reloads only when the ledger's count or
head changes.

Routes, all `GET`, all behind the session token and the Host check:
`…/tasks/<id>/verification`, `…/verification/evidence`,
`…/verification/evidence/<record>`, `…/verification/bundle/preview?mode=` and
`…/verification/bundle?mode=` (the ZIP, `Content-Disposition: attachment`
with a name built from the checked task ID and mode only). A failure answers
in JSON as every call does.

### The bundle

`bundle.build(task_path, mode)` returns the ZIP in memory and its manifest;
nothing is written beside the task. Files:

| Path | Content |
|---|---|
| `manifest.json` | Format, schema version 1, bundle ID, content digest, creation time, task, mode, snapshot, gate summary, ledger count/head/problems, counts by validity, files with SHA-256 and size, omissions, `excluded_by_mode`, limits, `signature: null` |
| `summary.md` | The same for people, from fixed words and saved values |
| `task/contract.json` | Task fields, `task.md` (masked, at most 64,000 characters), the saved acceptance record, the criteria judged against the exported ledger |
| `gate/evaluation.json` | The saved gate as saved, whether it is about the exported ledger, the exported count and head |
| `evidence/ledger.jsonl` | The ledger's complete lines, byte for byte |
| `evidence/validity.json` | Each record's result, validity, causes, check, criteria and run |
| `reviews/references.json` | The last review's verdict, settlement and references; review records; the saved findings |
| `verification/checks.json` | The last test stage's results without their output, and the test context |
| `history/events.json` | The workflow history |
| `logs/…`, `artifacts/…` | Detailed only: the logs and report copies records name, masked |

**One coherent view.** `consistent` reads `state.json`, `evidence.jsonl`
and `task.md` whole (`bundle.TAKEN`), then all three again; equal readings
were on disk together at one moment. The bundle is made from those bytes
only, and when it is made the three files are read once more: if they are
no longer those bytes (a run saved its state or appended a record while the
logs were read, somebody edited `task.md`), the bundle is discarded and made
again from a new view (Step 4 hardening, November 5, 2026). After four
attempts the export is refused (`Inconsistent`, HTTP 409): a task that is
being written is never bundled as coherent. No lock is taken, so an export
never holds up a run. On Windows a file a run is replacing at that moment
refuses to be opened for an instant: it is asked again for a bounded time
(`storage._unshared`), never taken for a missing file. A line the ledger had
not finished is left out and named. A saved gate whose ledger count and head
are not the exported ones
is kept as saved, marked `about_exported_ledger: false`, and the bundle is
incomplete. A damaged ledger is exported as it is, never repaired or
started again: its problems are counted in the manifest and said in
`summary.md`, and checking the bundle reports them.

**Identity and determinism.** Every JSON file is serialized one way (sorted
keys, two-space indent, UTF-8, final newline); ZIP entries have a fixed time,
permissions and system, the manifest first and the rest by name.
`content_sha256` is the SHA-256 of the manifest's compact canonical JSON
without `bundle_id`, `content_sha256` and `created_at` (the manifest cannot
contain its own hash); `bundle_id` is `EB-` and its first 16 hex digits. The
same state, ledger and mode give the same files and the same ID; two
exports differ only in `created_at`, so their ZIP bytes differ in the
manifest alone.

**Summary and detailed.** A summary bundle holds no logs or report copies
and says how many it left out. A detailed one adds each log and report copy
a trusted record names, only under `runs/iteration-NNN/` of the task, flat
or in one attempt folder `<phase>/attempt-NNN/` (`runfiles.LOG_NAME`, a name
pattern; every folder from `runs` on and the file checked with `lstat` and
`winacl.is_reparse_point`; opened with `O_NOFOLLOW` where the system has
it; the file opened compared with the file checked; size and time compared
after reading, and the name checked again to still lead to that same file,
unchanged and not a link), its last 256 KiB (1 MiB for a report), masked
with `verification.scrub`. A file replaced, grown or turned into a link
while it was read is left out (`changed_during_export`). Each copy names its
record and whether the file on disk was still the one the record hashed
(`matches_record`: `null` when it was too large to hash or the record kept
no hash); a copy that is not the one its record hashed is also named among
the omissions, so the bundle is incomplete. At most 60 such files and
24 MiB. Agent transcripts the
ledger does not name, the worktree, and files a manual check names outside
the task are never included.

### Checking a bundle

`bundle.verify(path or bytes)` opens the ZIP in memory and extracts nothing.
Limits: a 128 MiB archive, 400 entries, 64 MiB per entry, 192 MiB in all, and
a compression ratio of 250 for an entry over 1 MiB. Then:

- every entry's raw name must be a relative path of known characters, with
  no `..`, drive, colon, backslash or directory entry (checked on the name as
  stored: on Windows `zipfile` turns a backslash into a slash), no link, no
  encryption, and no name twice, also ignoring case;
- the manifest must be this format and schema version 1 exactly, and list
  safe, distinct paths with a SHA-256 and a size; it and every JSON file are
  read as untrusted data, and one nested more than `evidence.MAX_DEPTH` (64)
  levels is unreadable (an export nests fewer than 10);
- the manifest must list every file an export of schema 1 always writes
  (`bundle.REQUIRED`: `summary.md`, `task/contract.json`,
  `evidence/ledger.jsonl`, `evidence/validity.json`,
  `reviews/references.json`, `verification/checks.json`,
  `history/events.json`), whatever its hashes say (November 7, 2026): one it
  does not list is `REQUIRED_FILE_UNLISTED`, `MODIFIED`, since no export
  leaves it out. The gate file is the one record a task may lack (`NO_GATE`
  below); logs and report copies come with detailed bundles only;
- each listed file must be present with that size and hash (one listed and
  absent is `FILE_MISSING`, `INCOMPLETE`), no other file may be present, and
  the content digest and bundle ID must match;
- each JSON file must have the type and fields an export gives it
  (`bundle.SHAPES`), otherwise `RECORD_SHAPE`, `MODIFIED`: a gate, a
  contract or validity of another shape is never read as nothing to compare;
- the records must agree: the ledger's chain, count, head and problems as
  the manifest names them; validity as `provenance.recorded` gives it from
  that ledger; the saved gate's ID recomputed from its body (`gate.Gate.id`);
  the manifest's gate decision, `about_exported_ledger` and
  `completion_allowed` (only a `PASS` allows it) as the gate file holds them;
  each log naming a record that names it;
- the ledger on its own, whatever the manifest says of it (Step 4
  hardening, November 5, 2026): a ledger that fails its hash chain, has a
  line that cannot be read, more records than are read or a last record cut
  short is `LEDGER_DAMAGED`; one whose chain holds but that no longer holds
  the records the exported acceptance record had seen is
  `LEDGER_UNANCHORED`. Both are `MODIFIED`: the records contradict each
  other or the state, and the bundle cannot tell whether that happened
  before or after the export. A manifest that names the damage agrees with
  the ledger (no `LEDGER_MISMATCH`) and still does not make it intact;
- completeness on its own: a bundle with no gate file (`NO_GATE`), whose
  gate is about another state of the ledger (`GATE_NOT_ABOUT_LEDGER`), or
  whose contract holds no criteria record this version reads
  (`NO_CRITERIA`, November 7, 2026: without it, a ledger that lost records
  the state had seen cannot be told from the one exported) is `INCOMPLETE`
  even when its manifest declares nothing left out. An export of a task from
  before the gate and the criteria declares both omissions, so it was and
  stays `INCOMPLETE`.

Archive integrity (the files equal the manifest), ledger integrity (the
chain, and the records the state saw), completeness and authenticity are
four questions; a bundle answers the first three and never the fourth.
Records of a schema version this one does not know stay in a ledger whose
chain holds them; they are `INVALID` (`RECORD_UNKNOWN_SHAPE`) in
`evidence/validity.json` and never counted.

| Verdict | Exit code | Meaning |
|---|---|---|
| `INTACT` | 0 | Every file an export writes is listed, there, unchanged, of its shape, and agrees; the ledger passes its own check and holds what the state saw; the gate is about it |
| `INCOMPLETE` | 1 | What is there agrees; a listed file is missing, the export declared omissions, no gate evaluates the exported ledger, or the contract holds no readable criteria |
| `MODIFIED` | 2 | A file differs, an unlisted one was added, a file every export writes is not listed, a record is not of the shape an export gives it, or the records contradict each other, including a ledger that fails its own check or lost records the state had seen |
| `MALFORMED` | 3 | Not a ZIP, an unsafe or duplicate name, a link, or a manifest that cannot be read |
| `UNSUPPORTED` | 4 | Another format or schema version: nothing is taken as checked |
| `UNVERIFIABLE` | 5 | The file cannot be read, or it exceeds the limits |

`patchrondo bundle verify FILE [--json]` prints the verdict and exits with
its code; `patchrondo bundle export TASK [--detailed] [-o FILE]` writes a
bundle and never replaces an existing file.

### Limits

- Integrity is not authenticity. Nothing is signed: somebody who can write
  the bundle can rewrite every file and recompute every hash and digest. The
  cross-checks catch an edit that leaves the records contradicting each
  other, not a consistent forgery. The ledger itself has the same limit
  (section 14).
- The bundle says what was saved, not whether the worktree changed since:
  it does not fingerprint the files, and its snapshot is the gate's
  (`summary.md` says so). The Verification Center compares them when it is
  read; that comparison describes the moment of `checked_at` only.
- Exit codes are unchanged. Bundles made before the Step 4 hardening are
  read by the same rules: one of a damaged ledger, or one without an
  evaluation of its own ledger whose manifest declared nothing, which was
  `INTACT` then, is now `MODIFIED` or `INCOMPLETE`. The same holds for the
  checks of November 7, 2026: a bundle exported unchanged keeps its verdict
  (every export lists the required files with their shapes, and a contract
  without readable criteria was always declared incomplete); only a bundle
  changed after the export, or one whose ledger holds records `append`
  never writes, reads otherwise.
- A forger who rewrites the whole chain, the acceptance record and the gate
  consistently and recomputes every hash is not detected: nothing is signed.
- The check that a log's name still leads to the file that was read matters
  on POSIX; native Windows refuses to replace or remove a file that is open,
  and a file that grows is found by its size there.
- Masking recognizes the secret values of PatchRondo's own environment and
  common shapes; a detailed bundle can still hold a secret of another shape.
- Bundles and pages are built in memory within the limits above, two
  exports at a time per interface (HTTP 409 beyond that).
- The views were exercised with scripted providers only.

## 20. Adaptive Execution: records and limits

Phase 2.5, Adaptive Agent Execution, is planned in steps
([audit](PHASE_2_5_AUDIT.md), section 8). Steps 01 and 02 (November 8,
2026) add `execution.py`: data contracts and the resolution of limits.
Step 04 (the same day) records each agent call of a step whose project
enabled execution; see "Attempt lifecycle (Step 04)" below.

- **Records (Step 01).** `AttemptRecord` (one start of a provider CLI for one
  step, ID `CX-0001`), `StepExecution`, `ExecutionRecord`, `BudgetState`
  and `BudgetLine` with an explicit `Unit` (`claude_turns`,
  `provider_calls`, `seconds`, `tokens`). Loading is strict: an unknown or
  newer schema, a field of another type (`True` is not a number) or a record
  that contradicts itself raises `InvalidRecord`, and the saved value is
  left as it is. A state without the `execution` key has no record. An
  attempt's outcome describes the call only; nothing here can mark a phase
  or a task done.
- **Settings (Step 02).** `settings_of(cfg)` validates the optional
  `execution` section of `config.json` into `ExecutionSettings`: a profile
  (`ExecutionProfile`: `fast`, `standard`, `deep_autonomous`, `custom`),
  `ExecutionLimits` of three scales (a call and a step per role, the task),
  continuation and no-progress settings. `core.validate_config` calls it,
  which makes every reader of the configuration refuse a section this
  version cannot use; the section is never rewritten or defaulted into the
  file. Named profiles can only be narrowed; `custom` must give every
  limit; contradictory limits are refused rather than adjusted.
- **Limits (Step 02).** `resolve(cfg, provider, role, agent_values, …)`
  returns `EffectiveLimits`: the call's Claude turns and timeout with their
  `Source`, and the step and task budgets as `Unit` maps that
  `BudgetState.open` and `ExecutionRecord.begin_step` take. Off, it is the
  adapter's formula (`max_turns or workflow.claude_max_turns`,
  `timeout_seconds or workflow.agent_timeout_seconds`) and no budget. On,
  the profile's value is capped by an agent setting that is set and by a
  configured workflow value; replaced and capped values are listed in
  `notes`. Codex calls have no Claude turns (`NOT_APPLICABLE`) and no turn
  line in their step budget.

Boundaries:

- Only `core.py` imports the module: `validate_config` for `settings_of`,
  and the wrapper around a call with the user's release (Step 04;
  `tests/test_execution.py` checks the list). Since Step 06
  `continuation.py` reads the records too, never changing one; since Step 07
  `core._next_call` and `core._develop` read the continuation decision.
  `agents.command`, the
  adapters, `recovery` and the gate do not read the section or the
  resolution. Without the section, or with it off, commands, timeouts,
  events, checkpoints and pauses are what they were
  (`tests/test_execution_config.py`, `EngineCompatibilityTests`;
  `tests/test_attempts.py`, `LegacyTests`).
- Profiles are not agent presets (model and effort) and not gate policies
  (`gate.POLICY` stays `standard`). The section has no field for a model,
  a tool, a permission or a sandbox. `native_resume` accepted only `"off"`
  until Step 10 added `"probe_then_use"` (below).
- No task override and no global level: the project's configuration alone.
  `workflow.claude_max_turns` stays outside `core.TASK_OVERRIDES`; a task's
  turn limit stays the agent setting `max_turns` at task level.
- Step 04 freezes the resolution of a call's limits with the step (audit
  decision D2), so that a resume or a retry does not run with a policy
  edited meanwhile.

### Attempt folders (Step 03)

`runfiles.py` describes where a task's runs write and what readers accept:

    runs/iteration-NNN/<file>                       flat: every call and check of an iteration
    runs/iteration-NNN/test-draft-KK/<file>         one request for tests (`core._draft_folder`)
    runs/iteration-NNN/<phase>/attempt-NNN/<file>   one attempt of a step; phase `develop` or `review`

- **Allocation.** `allocate(task, iteration, phase, ordinal=None)` creates
  the folder of a new attempt exclusively (`mkdir` without `exist_ok`): a
  folder that exists, also one left by a crash, is never reused, and
  without an `ordinal` the number is past every attempt folder of the step.
  Iterations and ordinals are 1-999 (`execution.ITERATION_LIMIT`,
  `ORDINAL_LIMIT`), phases the values of `execution.Phase`; anything else,
  `True` included, is refused before a folder is made. `runs`, the
  iteration and the phase folder must be folders themselves, never a link,
  a junction or a file (`UnsafeFolder`). The adapter writes each attempt's
  `<role>.prompt.md`, `.stdout.log`, `.stderr.log`, `.reply.md` and
  `.active-process.json` there through `atomic_text` and `process.execute`,
  unchanged.
- **Readers.** The forced unlock (`TaskLock(force=True)`) reads every
  `*.active-process.json` at the depths writers use, whatever the folders
  are called (`process_files`): a malformed attempt name still counts, an
  unreadable or non-object file keeps the lock, and on native Windows any
  PID keeps it (`storage._alive`). The Logs tab (`app._logs`) lists each
  attempt folder as its own group after the flat files and the requests
  for tests of its iteration, by IDs `iteration-NNN/<phase>/attempt-NNN/<file>`
  matching `runfiles.LOG_NAME`, never through a link, a junction or another
  reparse point (`runfiles.attempts`, `plain_file`). The evidence bundle
  accepts the same names (`bundle.LOG_NAME` is `runfiles.LOG_NAME`) and
  checks every folder from `runs` to the file. A review record names its
  reply with `runfiles.log_name`, which for the flat folder is the name it
  always gave (`iteration-NNN/reviewer.reply.md`). The verification runner
  and the test stage keep their flat files.
- **Writers.** Since Step 04, `core._attempt` allocates the folder of each
  attempt of a recorded step, with the record's ordinal; a step without a
  record still gets the flat iteration folder. Tasks are never migrated: a
  task written flat stays flat, and a task that holds flat files, requests
  for tests and attempt folders is read whole.
- Tests: `tests/test_runfiles.py`.

### Attempt lifecycle (Step 04)

A step is recorded when it first starts while its project has
`execution.enabled` (`core._step_settings`, called before the event that
starts the step, so its frozen agent settings, its record and its frozen
limits are saved in one write). A step already recorded keeps its record and
its limits whatever the configuration says later; a step whose agent settings
were frozen without a record (started before, or by an earlier version) runs
as it started, flat; a task without the `execution` key gains none until such
a step. The record is `state["execution"]` (`ExecutionRecord`): the next
attempt number, the task's budget and the current step (`StepExecution`, with
its `CallLimits` and `profile`). Earlier steps leave the record; the task's
budget keeps their charges and the history keeps their events.

Each call of a recorded step goes through `core._attempt`, in this order:

1. `new_attempt` gives the next ID and the step's frozen `turn_limit` and
   `timeout_seconds`; the state is saved with `attempt_started`
   (`STARTING`). Nothing exists on disk for the attempt yet.
2. `runfiles.allocate` makes its folder with the record's ordinal,
   exclusively. A folder that exists is never written into: the attempt
   ends `ENVIRONMENT_BLOCKED` / `NOT_STARTED` and the run pauses with
   `attempt_folder_exists`; the next run takes the next ordinal. A link, a
   junction or a file in the way pauses with `system_error`.
3. `_invoke` calls the adapter with the step's limits given as agent
   settings (`timeout_seconds`, and `max_turns` for Claude), so that
   `agents.command` builds the command as for every call, and with a
   `providers.Observation` for a `metered` adapter. `process.execute`
   fills its `Launch`: the PID and what holds the process as soon as it
   exists; `on_start` after the process file is written, which saves
   `RUNNING`; `stopped` and `kill_refused` when it had to stop it. A start
   the caller cannot record (its save raises) stops the process.
4. The end is put in the state with `attempt_ended`: the outcome from the
   failure kind (`OUTCOME_OF_KIND`; the kinds and pause texts are
   unchanged), the termination (`EXITED`; `STOPPED` only when a process
   group or a job object took the last signal; `UNVERIFIED` otherwise;
   `NOT_STARTED` when no process started, which costs no provider call), the
   seconds measured, the fingerprint after, and the usage the CLI reported
   (`Usage.reported`: Claude's `num_turns`, Codex's tokens of
   `turn.completed`; unknown otherwise, charged as the most allowed). An
   answer is saved at once; a failure is saved by the pause, in the same
   write as the pause and any quota retry plan.

What a later run can prove (`core._settle_attempts`, first in every run and
in a request for tests): an attempt saved `STARTING` whose folder does not
exist never started a process, and is ended `INTERRUPTED` / `NOT_STARTED`.
Anything else without an end (a folder, a process that may not have written
its file yet, a `RUNNING` attempt, one whose CLI exited before its end was
saved), and an attempt that ended `UNVERIFIED`, is uncertain: the run pauses
with `attempt_uncertain` and calls nothing, and a Resume returns the saved
state until the user releases it (`core.release_attempt`, `patchrondo
release-attempt TASK CX-NNNN --confirm-stopped`; the acknowledgement and
the checks before it are Step 05's). The release holds the task lock, runs
nothing, changes no status and is refused while the attempt's folder holds a
process file whose process may be alive (`storage._alive`: on native Windows,
any). It ends an attempt without an end as `UNKNOWN`, charged as before, or
turns `UNVERIFIED` into `RELEASED`; nothing else of an ended attempt changes.

Boundaries of Step 04:

- No call is started by the record: a run makes the calls it made before,
  and a `max_turns` failure pauses after one call. The step and task budgets
  are charged and never reset; in Step 04 they refused nothing (Step 05
  enforces them, below). Deciding a further call from them is automatic
  continuation, a later step.
- Quota stays with `recovery`: a usage limit ends the attempt
  `QUOTA_EXHAUSTED` / `EXITED`, and a retry is a new attempt of the same step.
- The reviewer's command is built as always (read-only); a reply still goes
  through `parse_review`, the tests and `_complete`. In Step 04 an unreadable
  review was an attempt `COMPLETED` and a pause `invalid_review`; since
  Step 05 it is `INVALID_FINAL_OUTPUT` (records saved before are kept).
- Neither the record nor the history holds a PID or a provider session; the
  process file stays in the attempt's folder, which the lock reads.
- A request for tests (`draft_tests`) is not an attempt: it keeps its
  `test-draft-KK/` folder, and is refused while an attempt is uncertain.
- Tests: `tests/test_attempts.py` (a fake CLI in the process, crashes at
  each boundary, real processes for `Launch`), `tests/test_execution.py`
  (`AttemptLifecycleTests`).

### Outcomes, budgets and releases (Step 05)

**One mapping of outcomes.** `execution.outcome_of` reads how a call ended
and `execution.termination_of` whether its processes are known to have
stopped; `core._attempt` ends every attempt through them (the earlier
`core._outcome` is gone, `core._termination` only passes on what the
`Launch` saw). The order is: an answer; an interruption (`INTERRUPTED`); a
timeout of the process (`TIMEOUT`); a failure that names its kind, read
through `OUTCOME_OF_KIND` (`max_turns` → `TURN_LIMIT_REACHED`, `quota` →
`QUOTA_EXHAUSTED`, `empty_output`, `invalid_output`, `invalid_review` →
`INVALID_FINAL_OUTPUT`, `agent_error`, `model_unavailable` →
`PROVIDER_ERROR`, …); an error of the system (`system_error`, narrowed to
`PERMISSION_DENIED` for a `PermissionError` through `REFINED`); anything
else `UNKNOWN`. A kind that is not well formed keeps no kind; an engine
pause is never the end of a call. The saved `last_error.kind` and every
pause text are unchanged: the outcome only reads the kind. The adapters stay
the only classifier of provider output, and they decide from the CLI's own
result first (Claude's `error_max_turns` subtype, an `is_error` result)
and from text after that; what the agent printed while it worked is never a
diagnostic. A login or usage diagnostic on the CLI's standard error still
decides over the turn subtype, as before (`providers.OfficialCLI._step`).

Three things stay apart: the CLI's own end (`Termination.EXITED`), a
usable answer (`COMPLETED`: a developer's handoff that is not empty, a
reviewer's answer that `parse_review` reads and that `settle_review` finds
complete) and the end of a phase (the workflow's decision; `done` only
through `_complete`). The review's answer is now read inside its attempt
(`_attempt(..., accept=...)`), so an answer the workflow refuses ends the
attempt `INVALID_FINAL_OUTPUT` with the kind `invalid_review`, never
`COMPLETED`. Missing usage is never an answer either: it stays `UNKNOWN`
and is charged the most the call was allowed.

**Admission.** `ExecutionRecord.new_attempt`, the only place that adds an
attempt, refuses one that its step's budget or the task's cannot take
(`Inadmissible`, from `admission`). A call is asked for what it may use with
the step's frozen `CallLimits` (`call_request`: one provider call, its
timeout in seconds and, for Claude, its turn limit), which is also what it
is charged while it runs. Lines are asked in `ADMISSION_ORDER`: the step's
provider calls, Claude turns and seconds, then the task's provider calls,
Claude turns (when a task budget has them) and seconds; the first that
cannot take the call refuses it. Codex has no turn line. A line with an
unknown charge in it admits nothing (`BudgetLine.allows`). The budgets are
the ones frozen in the record when the step and the task first started: a
Resume, a quota retry, an edited configuration, `execution.enabled: false`
and a refreshed agent setting never raise, lower or resolve them again for
a recorded step, and a call of such a step is always started with the
step's turn limit and timeout, whatever the agent settings say (an adapter
that is not `configurable`, which would never be given them, makes no
recorded call: `configuration`).

A refusal pauses with `budget_exhausted` (`core.BudgetExhausted`):
`last_error.budget` and the `task_paused` event name the scope (`phase` or
`task`), the unit, the limit, what was used, the unknown charges and what
the call asked for; the message says it in words. Nothing is started, no
attempt and no ID are added, nothing is charged, the attempts, the ledger
and the findings are kept, and the phase, the iteration and the gate do not
change. What is read before that only says it earlier (`core._refusal`,
read-only): before the environment check of a run whose next call is a
development or a review (no `codex sandbox` or login probe starts for a
call that would be refused), before a review step begins (the task's budget
asked for the smallest call, `smallest_request`), and at a Resume, which
returns the saved state while the refusal holds (no event, no check, no
call). A budget cannot be amended in this version; a later mechanism may
resume such a task after an authorized adjustment.

A request for tests (`draft_tests`) of a task whose developer step is
recorded was, in Step 05, admitted by the task's budget and run with the
step's limits without being charged; since Step 05.1 it is an attempt of
that step (below).

**Quota recovery.** `recovery.py` stays the only owner of quota retries.
`run_task` passes it the refusal of the step's next call (`refused`): a
quota failure that no budget would let be retried stops the recovery with
`budget_exhausted` instead of planning one (`_decide`), and a saved plan
that a budget now refuses is stopped, never started: a supervisor's retry
does not proceed, and an explicit run goes on to pause with
`budget_exhausted`. The pause of the failure keeps its kind (`quota`), the
counters keep counting, and quota stays apart from `max_turns`, which is
never retried. With the standard profile a step allows two calls: one
failure and one retry; a second failure stops the recovery. A streak ends
(`note_progress`, unchanged) only when the task leaves the step of the
streak or ends: an answer received in the same step shows that the
provider answers again, but ends nothing, and neither the streak nor its end
is read as progress of the task.

**Releases.** `release_attempt` now needs `confirm=True` (`--confirm-stopped`):
PatchRondo cannot verify that a call's processes stopped, and an absent
process file is no proof. It is refused unless the task is paused (a task a
lost run left `running` is resumed first, which pauses it naming the
attempt), unless the state and the record are of the task named, for an ID
that is not an attempt ID, for any attempt but the uncertain one, while the
attempt's folder cannot be read or is not a plain folder, and while a
process file there names a process that may be alive. It ends an attempt
without an end as `UNKNOWN` with the most it was allowed still charged; its
files are never used as an answer and nothing is undone. `attempt_released`
records, in fixed words, the acknowledgement (`processes_stopped`), what was
known before (`no_end` or `unverified`), the process files found, the
outcome and `effects: "unknown"`. Nothing releases an attempt
automatically, and process trees stay unsupervised on native Windows.

- Compatibility: for a task never recorded (no `execution` key, no attempt
  folder) and for a step started before execution was enabled, nothing of
  this applies. In Step 05 disabling execution let the steps that started
  afterwards run unrecorded; Step 05.1 binds the task's policy (below). Saved
  records, IDs, folders and checkpoints are read as they are; nothing is
  migrated.
- Tests: `tests/test_budgets.py` (each budget at its limit, unknown turns,
  idempotent Resume, frozen budgets across configuration changes and
  disabling, refreshed agent settings, adapters, requests for tests, quota
  recovery at and within the boundary, saved plans, uncertain attempts,
  releases), `tests/test_execution.py` (`OutcomeTableTests`,
  `AdmissionTests`), `tests/test_attempts.py` (an unreadable review).

### Budget integrity (Step 05.1)

**A task is bound to its execution policy.** The first recorded step of a
task opens its record with the project's `execution` section as it was then
(`ExecutionRecord.policy`, validated by `execution.bound_policy`, enabled,
at most 20,000 characters of JSON; the record is then saved as schema 2).
Every later step of that task is recorded and resolved from that policy
(`execution.governed`: the project's configuration with the task's own
`execution` section), whatever the project says now: turning the section off,
removing it or choosing another profile applies to tasks recorded
afterwards. Workflow values and agent settings still come from the
configuration in effect and can only narrow a limit. The task's budget is the
one in its record, never opened again, so a Resume never resets what was
consumed. A step whose agent settings were frozen without a step record (a
pause between the two) is recorded when it starts: in a recorded task every
call is an attempt, so such a step never made a call.

A record saved before the binding (schema 1, no policy) is not rewritten. Its
next step uses the project's section while it is enabled, without writing it
into the record; with the section off or missing, the run pauses with
`execution_policy_missing` (`core.ExecutionUnbound`) before anything of the
step is frozen, and a Resume returns the saved state until the section is
on again.

**A lost record is never taken for a task without one.** A state without the
`execution` key whose `runs` folder holds an attempt folder
(`runfiles.attempts`, the folders only a recorded call makes) pauses with
`execution_record_missing` (`core._require_record`), in a run and in a
request for tests, and a Resume returns the saved state while it lasts. A
`runs` folder that cannot be read counts as such a sign. A record that
cannot be read pauses with `execution_unreadable` as before; neither is ever
replaced or followed by a run without a record. A task created and run
without a record, with flat files only, runs as before.

**A request for tests is an attempt.** In a recorded task, `draft_tests`
makes its call through `core._attempt(..., draft=True)` as an attempt of the
developer's step of the iteration (`AttemptRecord.draft`, the folder
`test-draft-KK`; the attempt is saved as schema 2). It is admitted by that
step's budget and the task's before anything starts, saved `STARTING` before
its folder is made (exclusively, past every `test-draft-*` folder of the
iteration: `core._draft_name`, `_make_draft`), charged once, ended with its
outcome and usage, and held while uncertain like any attempt; its journal
events keep `step: "test_draft"` and its `attempt_started` event says
`purpose: "test_draft"`. It is not a new iteration or step, writes no test
result or evidence, and leaves the `tests_disabled` pause, its `last_error`
and the review as they were. With the standard profile a developer step's
two calls are the development and one request. A recorded task whose record
has no developer step of the iteration gets no request (`configuration`),
and a task never recorded asks as before, in a new `test-draft-KK`, without a
record.

**Releases** stay the operator's assertion (`--confirm-stopped`): they prove
no termination, never release a call whose process file names a process
that may be alive, keep an unknown outcome unknown and a timeout a timeout
(the step's status stays `stopped`, never an answer received), keep every
charge, and are recorded in the history. A request for tests lost in a crash
is released the same way.

- Tests: `tests/test_budgets.py` (`BindingTests`, `RequestForTestsTests`,
  `ReleaseMeaningTests`), `tests/test_execution.py` (`SchemaTwoTests`, the
  schema versions in `VersionTests`).

### Continuation briefs (Step 06)

`continuation.py` prepares what a new call of a step would be told about the
work so far, after a call of that step ended without the answer its role
needs: Claude's turn limit, a timeout, an answer the workflow could not read.
The new call is a fresh call; the provider's own session is never resumed
and its memory of the earlier call is never assumed. Since Step 07
`core._next_call` prepares a developer's brief for an automatic continuation
(see "Automatic continuation of the developer (Step 07)" below), and since
Step 08 a reviewer's for `core._review_prompt` after a review call whose
answer could not be used; a brief still starts no call by itself.

Two layers:

- `gather(task_path, state, workspace, *, task_id, iteration, role,
  attempt_id=None, settings_digest=FROZEN)` reads what is on record and
  returns a `Checkpoint`: the execution record and the step's last attempt,
  the settings digest frozen with the step, the criteria judged against the
  ledger (`acceptance.judged_now`), every evidence record assessed against
  the current fingerprint (`provenance.assess`), the findings, the handoff
  (developer) and the reply the previous call left in its attempt folder,
  when it left one. Git is read with `gitops.READER` (fingerprint, `status`,
  `HEAD`): nothing is written into the worktree's Git directory, and no lock
  is taken. It writes nothing and changes nothing in `state`.
- `build(checkpoint, *, limit=12000)` is pure: the same checkpoint gives
  the same text byte for byte. It returns a `Brief` (task, iteration, phase,
  role, previous attempt and outcome, settings digest, fingerprint of the
  files described, the text, its SHA-256, and what was left out to fit).
  `Brief.section(task_id=…, iteration=…, role=…)` hands the text only to
  the task, iteration and role it was built for: a developer's brief is
  never a reviewer's. `prepare` is the two together.

`gather` raises `Unavailable` with a typed `Reason` instead of preparing a
brief that would describe another call: another task (its state, its folder
or its record), a finished task, another iteration, phase or provider, no
record, an unreadable record, no current step, no attempt, an attempt that
is not the step's last, an attempt that may still run (`ATTEMPT_UNCERTAIN`:
no end on record, or stopped unverified), any process file under the task's
`runs` (`PROCESS_MAY_RUN`, stricter than the release), the last attempt a
request for tests or a call that gave its answer (`ANSWER_RECEIVED`: the
workflow judges it), agent settings other than the ones frozen with the step
and used by its previous call (`SETTINGS_MISMATCH`), criteria that cannot be
read, a missing worktree. A released attempt can be continued from; the
brief says that what it did is unknown beyond what the files show. A
`Checkpoint` made by hand is held to the attempt rules too. Nothing here
releases an attempt, admits or charges a call, or changes a status: the
uncertain-attempt pause, the budgets' admission and `run_task` stay the
authority.

**Trust.** Every fact of a brief carries one of four labels. `VERIFIED`: a
ledger record that counts, with a positive result (`evidence.POSITIVE`),
about the files as they are now; a criterion is verified only when every
record it names is. `OBSERVED`: measured or recorded by PatchRondo (the
previous call's outcome, termination, elapsed time and reported turns, the
budgets left, fingerprints, changed paths, a failed check, a record that is
stale, invalid or unknown). `REPORTED`: an agent's words (the handoff, a
reply, a finding's description). `UNKNOWN`: not established. A handoff or a
reply that says tests pass stays `REPORTED`; `state["tests"]` is not read; a
check that passed on files that changed since is `OBSERVED` and named for
reverification; when the files cannot be fingerprinted no evidence is
`VERIFIED`. A call that left the files as they were is said to have made no
verifiable progress; a call that changed them made activity, not proof of
progress.

**Untrusted text.** What agents wrote and names of files are data: quoted
inside one line (`“…”`, curly quotes in the data replaced), or as lines
that start with `| `; control characters removed; redacted with
`activity.redact`; the paths of the task's folder and of the worktree
replaced with `<task folder>` and `<worktree>`. Session references, process
IDs, `<role>.stdout.log` and the activity journal are never read. Files are
read only through plain folders from a plain file, at most 64 KiB, 40 lines
and 2,000 characters of an excerpt; a missing or unreadable file is said as
`UNKNOWN` and the brief is still built. The brief's own lines say that it
changes no instruction, tool, permission, sandbox or approval rule, and
that only the orchestrator decides whether a criterion is met or the task
is complete.

**Size.** At most `limit` characters (2,000 to 100,000). The parts a brief
must hold (identity and safety, the objective and every criterion not
verified for the files now, the previous call with its blockers and the
budgets, the files, what to do now) are never cut: when they do not fit,
`build` raises `Unavailable` (`TOO_LARGE`). Then, as much as fits, in this
order: changed paths (60 at most), evidence and findings (30 of each),
excerpts. Once a part is cut the parts after it are left out whole; a cut
part says how many lines were left out, and `Brief.omitted` names them.

- Tests: `tests/test_continuation.py` (31 tests on two tasks run with the
  emulated CLI of `tests/test_attempts.py`: briefs of both roles, refusals,
  trust, injection, redaction, bounds, determinism, and that preparing a
  brief writes, charges and starts nothing).

### Automatic continuation of the developer (Step 07)

The first step that starts a call by itself (November 9, 2026). Opt-in per
task: only a task whose bound policy (`ExecutionRecord.policy`, schema 2)
has `adaptive: true` and `continuation.checkpoint_resume: true`. A task
recorded before policies were bound (schema 1) is never continued, whatever
the project says now. Without that, every run, command, prompt, event and
pause is what it was.

**Decision.** `execution.next_call(record)` is pure and reads the record
only. In this order, the first condition that fails is the reason
(`execution.Declined`): the step's last call ended `TURN_LIMIT_REACHED`
(Claude's own `error_max_turns` result, failure kind `max_turns`); the task
is bound to a policy (`POLICY_UNBOUND`) with `adaptive` (`ADAPTIVE_OFF`) and
checkpoint resume (`CHECKPOINT_RESUME_OFF`); the step is the developer's,
with Claude (`NOT_THE_DEVELOPER`; since Step 08 the ending each phase may be
followed after is `execution.FOLLOWED`, and that code is no longer given);
the call was not a request for tests
(`TEST_REQUEST`) and ended by itself, `Termination.EXITED` (`NOT_SETTLED`);
no call of the step was released by the user (`RELEASED_ATTEMPT`: its
effects are unknown, so nothing that could repeat them starts automatically);
fewer than `AUTOMATIC_CONTINUATIONS` (1) continuations were made in the step
(`LIMIT_REACHED`, a temporary bound; Step 12 replaced it for the developer, see
"Adaptive decision policy (Step 12)"); and a call fits what the budgets have
left (`BUDGET`). The first
four reasons are `NOT_OPTED_IN`: nothing is recorded for them.
`core._next_call` then adds what only the run saw: the call that failed is
the one just started (`held["attempt"]`), a process group or a job object
held it and no last signal was refused (`PROCESS_TREE_UNVERIFIED`; agents
had neither on native Windows, so no continuation started there, decision
D4, which Step 09 narrows below), and `continuation.prepare` gives a brief of this task, iteration,
role, previous call and frozen settings digest (`BRIEF_UNAVAILABLE`, with
the brief's own `Reason`, among them `PROCESS_MAY_RUN` for any process file
in the task's runs).

**Sizing.** `ExecutionRecord.sized_call()` starts from the step's frozen
`CallLimits` and lowers the Claude turn limit to the turns, and the timeout
to the seconds, that every limited line of the step's budget and the
task's has left (`BudgetLine.remaining`, 0 while an unknown charge is in
it). It never raises a limit and never changes a charge: a call that
reported 41 turns of 40 keeps its 41, and the next is sized from 80 − 41 =
39. No call is sized when a line has no provider call or no Claude turn
left, or fewer seconds than `CONTINUATION_SECONDS` (60, or the step's
timeout when lower). The result is admitted by `ExecutionRecord.admission`,
the one rule that admits calls, with the smaller limits (`call_request`).
An attempt saved with limits below its step's must be a continuation, and
no saved attempt may have more than its step's (`StepExecution`); a request
for tests is never a continuation (`AttemptRecord`). An older version reads
a record with a smaller continuation as invalid (`execution_unreadable`):
it fails closed.

**The call.** `core._develop` (since Step 08 `core._continued`, for both
roles) wraps the developer's `_attempt`. A call that
answers returns as before. An `AgentFailure` of kind `max_turns` from a
recorded step goes to `_next_call`; anything else (an interruption, an
error of the system, any other failure) goes to the run's pause unchanged.
When a continuation is allowed: the environment is checked again
(`_environment`, as before every provider call), then `_attempt` starts the
new call with `continuing`: a new `CX-` ID, `ContinuationMode.CHECKPOINT_RESUME`,
the next ordinal of the step and its own `develop/attempt-NNN/` folder, the
same frozen agent settings and command builder, the smaller limits passed
as `max_turns`/`timeout_seconds` only. The `continuation_started` event and
the new call as `STARTING` are saved in one write, before its folder exists,
with the previous call's end (unless the environment check saved that end
just before). Its prompt is `_developer_prompt` built
again (the modified files as they are now) with the brief's text appended
after every instruction (`Brief.section` for this task, iteration and
role); the brief tells the developer to read the files first, not to assume
that what the previous call began finished, and not to repeat an action
outside the worktree whose outcome is unknown. When the continuation also
ends with the turn limit, `_next_call` decides again (`LIMIT_REACHED` until
Step 12; since then the budgets and the calls' activity decide).
`iteration` and `max_iterations` are not touched; the tests, the review and
the gate follow the developer's final answer exactly once, as before.

**When none follows.** For an opted-in task, `continuation_declined` records
the trigger, the reason, the continuations made and, for `BUDGET`, the
refusal, and the call's failure is raised again with its kind (`max_turns`)
and provider, its message ending with the reason in fixed words: the pause
and the recovery decisions are those of before. A Resume is an ordinary
call (`ContinuationMode.NONE`, the step's full limits), admitted by the
budgets as in Step 05.

**Crash safety.** A crash before the combined write leaves the previous call
saved as `RUNNING` (or, when the environment check saved it, ended):
the next run pauses with `attempt_uncertain`, or makes an ordinary call
that the budgets admit or refuse; the continuation is never started from a
half-saved decision. A crash after it leaves the continuation `STARTING`
without a folder (closed as `NOT_STARTED`) or `RUNNING` (`attempt_uncertain`).
No provider call is started twice.

**Events.** `continuation_started` (`attempt`, `after`, `mode`,
`continuation` and `of`, the applied `turn_limit` and `timeout_seconds`, the
step's frozen `step_turn_limit` and `step_timeout_seconds`, and `remaining`:
scope, unit, limit, used, unknown and remaining of every limited budget line
before the call was charged); `continuation_declined` (`after`, `reason`,
`made`, and `budget`, `process_tree` or `brief`); `attempt_started` and
`attempt_ended` gain `continuation` (and `after`) for a continuation only.
No event of a task that did not opt in changes (`DECIDED` holds).

**Not in this step.** The reviewer was not continued (see Step 08 below),
no provider session is resumed (Step 10), progress is not measured (Steps
11-12), and a released call blocks automatic continuation of its step
rather than being reconciled (Step 09).

- Tests: `tests/test_auto_continuation.py` (28 tests: the continued step
  end to end with the emulated CLI of `tests/test_attempts.py`, the sizing
  examples, every declined reason, crash and interruption, the bound
  policy, the controller on edited states, and `next_call` on records made
  by hand). Eighteen new mutation protections, named `continuation:`.

### Automatic continuation of the reviewer (Step 08)

November 9, 2026. The same opt-in as Step 07 (a bound policy, schema 2, with
`adaptive` and `continuation.checkpoint_resume` true), the same decision,
sizing, controller and events: no second budget manager and no second
controller. A reviewer call whose final answer could not be used as a review
is followed by **one** new, complete and independent review of the same
files, in the same iteration and `review` phase.

**What is followed.** `execution.FOLLOWED` names, by phase, the one ending a
continuation may follow: for the developer `TURN_LIMIT_REACHED` (failure kind
`max_turns`), for the reviewer `INVALID_FINAL_OUTPUT` with failure kind
`empty_output` (no final answer, or an empty one), `invalid_output` (a final
answer too large) or `invalid_review` (an answer `parse_review` cannot read,
truncated JSON included, or an approval that leaves a criterion of the
reviewer without an outcome, `IncompleteReview`). These come from the CLI's
final result and the backend's reading of it (`execution.outcome_of`), never
from what the agent wrote while it worked. A review that was read ends its
attempt `COMPLETED` and is never followed, whatever its verdict: a valid
`CHANGES_REQUESTED` or `BLOCKED` goes through settlement and the workflow
as before, and criticism is never taken for a failure. A reviewer's turn
limit, quota, a timeout, an interruption, a permission or environment error
and a provider error are not followed (`NOT_AN_UNUSABLE_ANSWER`, opted-out:
nothing is recorded), as for the developer.

**Decision.** `execution.next_call` reads the phase's ending first, then the
Step 07 conditions in their order, and for a review one more:
`WORKSPACE_CHANGED` when the call's `workspace_before` is unknown or differs
from its `workspace_after` (a reviewer is read only, and a second review
must be of the files the first was asked about and the tests ran on).
`NOT_THE_DEVELOPER` is no longer given (kept so a saved event stays
readable). `core._next_call(…, role)` then adds, for both roles, the call
that failed being the one just started, the process-tree rule of decision
D4 (none on native Windows until Step 09 narrowed it), the brief of this task, iteration, role,
previous call and frozen settings, and for a review that the brief's
fingerprint of the files now equals the call's `workspace_after`
(`WORKSPACE_CHANGED`, `changed_after_call` or `unknown`); a different role's
step raises the failure unchanged. `sized_call` sizes the call from what
every budget line has left: calls and seconds for any provider, Claude
turns only for Claude (a Codex step has no turn line and its continuation
no turn limit).

**The call.** `core._continued` (Step 07's `_develop`, now for both roles)
wraps `_attempt`. For the reviewer it passes `accept`, the review's reading
(`parse_review` then `settle_review`), to each call's attempt: an answer it
refuses ends that attempt `INVALID_FINAL_OUTPUT` and nothing of it is kept,
settled, recorded in the ledger or linked to a finding (`settle_review`
raises `IncompleteReview` before it records anything). Only a failure of a
kind its role may be continued after reaches `_next_call`; every other
failure, and the continuation's own failure, go to the run's pause as before.
The environment is checked again (`reviewer_ready`, reviewer only). The
continuation is a new `CX-` attempt in its own `review/attempt-NNN/`
folder, as `CHECKPOINT_RESUME`, with the same frozen agent settings and
`agents.command`: the reviewer's read-only restrictions (Codex `read-only`
sandbox and `--ephemeral`, Claude `--restricted` with `Read,Glob,Grep` only
and no MCP), the same model, no custom arguments, no native session resume;
only `max_turns` (Claude) and `timeout_seconds` may be lower. Its prompt is
`_review_prompt` with the same instructions, the same criteria and evidence
brief, the same test results and the same answer format, followed by the
checkpoint brief (`continuation` parameter, empty otherwise). The answer
that is read is settled exactly once, through findings, the evidence ledger
(its record names the continuation's own reply file), the code approval and
the gate. A continuation whose answer cannot be used either is not followed
again (`LIMIT_REACHED`); the task pauses with that failure's kind, as before.
Nothing before the review runs again: no developer call, no test run, no
request for tests.

**The brief.** `continuation.prepare(role="reviewer")` already accepted an
attempt that ended `INVALID_FINAL_OUTPUT` (only `COMPLETED`, a request for
tests and an uncertain attempt are refused), so its eligibility did not
change. The previous reply is quoted as `[REPORTED]` data with `| ` before
each line, cut with "(cut)" when longer than an excerpt, never `VERIFIED`;
an empty answer leaves no reply file and is said as `[UNKNOWN]`. The
reviewer's "what to do now" gained one line: a new, complete and independent
review, never a repair, reformat or completion of the previous answer, and
never its verdict, issues or outcomes taken over.

**Files that changed.** A reviewer call that changed the files is not
followed: the pause keeps `invalid_review`, the attempt record keeps both
fingerprints, nothing is undone, and the next Resume finds the test results
about other files (`stale_tests`) and runs the tests again before any review.

**Events.** As in Step 07, with `phase: "review"`; `continuation_started`
gains `brief`, the SHA-256 of the brief its prompt carries (both roles);
`continuation_declined` gains `workspace` for `WORKSPACE_CHANGED`. A review
that settles after a continuation is one `review_completed`; the first
attempt's `attempt_ended` says `INVALID_FINAL_OUTPUT` with its failure kind.

**Crash safety.** As in Step 07: the decision event and the continuation's
`STARTING` record in one write, before its folder exists; an attempt
without an end pauses with `attempt_uncertain` until the user releases it;
a released call of the step blocks every automatic continuation of it; the
count of continuations is read from the saved attempts, so a Resume never
resets it.

**Not in this step.** Crash reconciliation and process-tree supervision on
native Windows (Step 09), native session resume (Step 10), progress and
stagnation (Steps 11-12), the Execution Center (Steps 13-14).

- Tests: `tests/test_reviewer_continuation.py` (28 tests with the emulated
  CLI of `tests/test_attempts.py`: Codex and Claude reviewers, every kind of
  unusable answer, valid verdicts never followed, settlement and the gate
  after a continuation, two unusable answers, budgets, quota and timeouts,
  D4, files changed during and after the call, a released call, crashes,
  both steps continued in one task, the controller on edited states, the
  brief bound to its role, and `next_call` on records made by hand). Four
  new mutation protections, named `continuation:`; two Step 07 ones
  follow the generalized code and two more also run the new tests.

### Crash reconciliation and process supervision (Step 09)

November 10, 2026. A run that finds a call of the task that may still be
running no longer always waits for the user: it reads what is on record of
that call and settles it when, and only when, that proves something. Agent
calls of a recorded task are supervised as a whole process tree, on native
Windows by a job object made before the CLI runs. Decision D4 is narrowed,
not lifted: an automatic continuation follows only a call whose whole tree
was held and confirmed ended, and on native Windows a real CLI is still not
continued until the end-of-phase validation with real providers.

**The launch record.** Each attempt of a step whose adapter reports its
process (`OfficialCLI`, `metered`) has `launch.json` in its own folder,
written atomically by `core._mark` at four moments: `prepared` once its
folder exists and before the CLI is asked to start; `launching` from
`process.Launch.on_launch`, right before the process is created (if it
cannot be written, nothing is created); `started` from `on_start`, with the
process's identity and what holds it (`Launch.recorded()`: `pid`, `start`
from `procinfo.identity`, `tree`, `kill_on_close`, `owner_pid`,
`owner_start`), before RUNNING is saved; `ended` from `on_end`, before the
process file is removed, with `stopped`, `kill_refused`, `tree_ended` and
`left_behind`. It is a private file of the run folder: not a log (the Logs
tab and the bundle never take it), never in the history, the report or
`last_error`, which name codes only. A supervised call's process file
(`*.active-process.json`) carries the same metadata beside `pid` and
`command`; files of other calls keep their two fields.

**Reconciliation** (`reconciliation.assess`, read only). For the task's
uncertain attempt (`StepExecution.uncertain`) it reads the attempt folder,
its launch record and its process files, and asks the system about each
named process through `procinfo.tree_state`. Its findings:

| Finding | When | What `core._settle_attempts` does |
|---|---|---|
| `NEVER_STARTED` | STARTING and its folder missing, or its launch record still `prepared` with no process file | Ends it `NOT_STARTED` (outcome `INTERRUPTED`, no provider call charged); the run goes on |
| `TERMINATED_UNRECORDED` | Its launch record says `ended` with the tree confirmed ended and no stop refused, or every process it names is shown gone by its identity | Reconciles it (`ExecutionRecord.reconcile`, `Termination.RECONCILED`; an attempt without an end gets the outcome `UNKNOWN` and keeps the most it was allowed as its charge, one stopped unverified keeps its outcome), writes `attempt_reconciled`, pauses once with `attempt_reconciled` |
| `ACTIVE` | A process it names is shown running (its own, a member of its group, or the run that holds its job object) | Pauses with `attempt_uncertain`; no release is offered |
| `UNCERTAIN` | No launch record (a version before Step 09, an adapter that reports no process, a run lost before writing it), `launching` with no process named, a process without identity, descendants nothing held, an answer the system did not give | Pauses with `attempt_uncertain` and the diagnosis |
| `CORRUPT` | A launch record that cannot be read or names another attempt, a stage that contradicts the saved status, a folder that is missing after a start or is not a plain folder | Pauses with `attempt_uncertain` and the diagnosis |
| `TERMINATED_RECORDED` | The attempt's end is saved and settled | Nothing (shown by the diagnosis) |

A process named by its PID alone never settles anything, on any system. A
missing process file is never proof, and a reply file is never an answer:
the attempt's outcome is `UNKNOWN` and its files are not used. The pause of
`attempt_uncertain` keeps `last_error.reconciliation` (attempt, finding,
codes of what was shown and what is not known, the launch stage), and its
message says them in words (`reconciliation.WORDS`). A Resume while the
finding is still `ACTIVE`, `UNCERTAIN` or `CORRUPT` returns the saved state
(`_still_uncertain`: no event, no environment check, no provider call); once
it settles, the next Resume acts on it. After `attempt_reconciled` the user
resumes to start a new call of the step, admitted by its budgets: nothing
repeats a call with unknown effects by itself, and no automatic continuation
follows in that step (`Declined.RECONCILED_ATTEMPT`, as for a released call).

**The one rule for a process tree** (`procinfo.tree_state`, used by the
reconciliation, `release_attempt` and `TaskLock(force=True)`). First the
process itself, by its identity; without one, on POSIX whichever process
has its PID counts as it, and on native Windows nothing is known
(`no_identity`). Once it is gone, what it started: on POSIX its process
group (the PID, since every call starts a new session), gone when the
system knows no member (`killpg(pgid, 0)` answers ESRCH); on native Windows
only a job object set to stop its processes when its last handle closes,
once the owner that held that handle is shown gone too (`job_closed`).
Anything else is `UNKNOWN`. `storage.may_run` applies it to a process file:
a file without identity (every file before Step 09, every unsupervised
call) keeps the earlier rule, its PID alone through `_alive` (always alive
on native Windows), with its group on POSIX added; a file with identity
goes through `tree_state`. The forced unlock refuses any process file not
shown gone. The runner's own lock keeps its rule; on POSIX a lock whose PID
now belongs to another process (the identity it saved, `start`, differs)
no longer blocks `--unlock` (`storage._recycled`); on native Windows a stale
lock still needed a person until Step 15B.3 ("Task-lock recovery and the
status of an ending run", below).

**Release.** `release-attempt` without `--confirm-stopped` prints the
diagnosis (`core.diagnose_attempt`: the finding with what was shown and what
is not known, the recorded outcome and charges, whether the files changed
since the call started, whether the lock is held, whether a release would
be refused or a Resume settles it by itself) and refuses, as before. With
it, the release is still the user's statement, refused while a process file
or the launch record names a process shown running, or a process file's
process is not shown gone (`storage.may_run(…, leader_only=True)`: what that
process started is the user's statement). It never marks a call
`COMPLETED`, never changes a charge, never runs anything and never allows a
continuation in its step.

**A continuation that was due.** A run lost after a call's end was saved
(the environment check saves the state before a continuation) and before
its continuation started, a continuation saved as STARTING and never given
a process, or a pause that stopped one before its call, leave the step's
last call one that `execution.next_call` allows to be followed.
`StepExecution.last_call` is the last attempt past continuations that never
started a process; `next_call` and `continuation.gather` follow it, and such
continuations are not counted as made. At the next Resume `core._due`
(read only: the record and the trigger's launch record) admits the smaller
call it would be (`_refusal`), and `core._resumed` carries it out through
`_next_call(…, resumed=True)` with every condition checked again, the brief
included: `continuation_started` says `resumed: true`. When a condition no
longer holds, nothing is recorded and the run makes the step's ordinary
call, as before. The bound of one continuation per step (since Step 12: the
reviewer's one new review, and the developer's budgets and activity) and the
sizing of `sized_call` are unchanged: a budget-sized continuation is never
replaced by a full-size call.

**Supervision** (`process.execute(supervise=True)`, passed by
`OfficialCLI._step` with `launch` for every recorded call, unless
`PATCHRONDO_SUPERVISION=0`). On native Windows: a job object is created
with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, read back before it is used
(breakaway is never allowed); the CLI is created with `CREATE_SUSPENDED`,
put in the job, identified, its process file written and `on_start` (the
`started` record and RUNNING) done, and only then resumed
(`process._resume`, the first thread found with `CreateToolhelp32Snapshot`).
Nothing it starts can be outside the job, and when the run ends however it
ends (a crash, `TerminateProcess`, a power loss) its handle closes and the
system stops every process of the job. A stop (timeout, interruption)
counts only once the job reports no running process
(`JobObjectBasicAccountingInformation`, within `GROUP_SECONDS`); otherwise
`kill_refused`. If the job cannot be made first, the process is put in one
after it starts, without kill-on-close; if it cannot be put in one, it is
resumed and runs as `CHILD`, said in its result; if it cannot be resumed, it
is stopped, its process file removed, and the call raises (`NOT_STARTED`).
On both systems, once the CLI exits by itself, what it left running is
stopped and the tree confirmed ended (`process._settle_tree`: the job's
count given `SETTLE_SECONDS` to reach none, or the group probed and sent
SIGKILL): `Result.tree_ended`, `left_behind`. The CLI still ended by itself
(`EXITED`); a tree that cannot be confirmed ended makes the call stopped
with its stop refused, and `OfficialCLI` raises `process_tree_unconfirmed`
(outcome `UNKNOWN`, termination `UNVERIFIED`): its answer is not used and
the next run holds the task until it is shown ended or released. Unrecorded
calls, the verification runner and the test stage are started as before.

**D4, narrowed.** `core._tree_declined` reads how the call was held (from
`_attempt`'s `held`, or from the trigger's launch record at a Resume):
`PROCESS_TREE_UNVERIFIED` unless a process group or a job object held it, no
stop was refused and its whole tree was confirmed ended (`ended`);
`DESCENDANTS_LEFT` when the CLI left processes running (they were
stopped); `WINDOWS_NOT_VALIDATED` for a real CLI (`live`) on native Windows
while `core.WINDOWS_REAL_CONTINUATION` is false, as decided by the project's
owner until the end-of-phase validation with real providers. With simulated
providers a supervised call on native Windows may be continued, which
`tests/test_supervision.EngineTests` shows with real job objects. A legacy
or unsupervised call is never continued.

**What is not shown.** A POSIX process that leaves its group (`setsid`)
escapes it, as before; POSIX has no equivalent of kill-on-close, so after a
lost run a CLI goes on until it ends and the task stays held meanwhile
(`ACTIVE`). On POSIX a crash between the process's creation and its process
file leaves `launching` with nothing named (`UNCERTAIN`); on native Windows
the process is suspended until both exist. A crash on native Windows before
the process is put in its job leaves a suspended process that never ran. A
handle to the job duplicated by another program would keep it open. Real
Claude Code and Codex inside a job object that refuses breakaway have not
been run (no authorized real call): their compatibility is unknown, which
is why real CLIs on native Windows are not continued, and
`PATCHRONDO_SUPERVISION=0` starts recorded calls as before Step 09 (with
nothing then confirming a tree, no automatic continuation follows any
call). The dashboard's Stop stayed POSIX only at this step; on native
Windows an interruption of the run (Ctrl+C in its terminal) stops a
supervised call's whole tree, and since Step 15B.2 so does the dashboard's
Stop, through a request the run carries out.

- Tests: `tests/test_reconciliation.py` (engine runs with the emulated CLI,
  crashes at every point of a call's start and end, every finding, release
  and diagnosis, continuations after a crash, budgets, the D4 rule) and
  `tests/test_supervision.py` (real local process trees with a heartbeat
  grandchild: normal ends, children and grandchildren, timeouts,
  interruptions, refused stops, refused or impossible jobs, a process that
  cannot be resumed, PIDs without identity or recycled, a live descendant
  blocking unlock, a lost run whose job the system closes on native Windows
  and whose group goes on on POSIX, an unrelated process left alone, and
  whole runs of a scripted CLI). Job objects are checked on native Windows
  only, groups on POSIX only.

### Native session resume (Step 10)

November 10, 2026. An automatic continuation (Steps 07-08) may go on in the
session of the call it follows, instead of a new call with a checkpoint
brief, when the task asked for it and the installed CLI's own help shows
that it can be done with the step's settings. It is off by default, it never
adds a call, and no real CLI is resumed natively by this version: only
simulated providers are, until the validation with real providers at the end
of Phase 2.5 (`sessions.VALIDATED_PROVIDERS` is empty).

**The request.** `execution.continuation.native_resume` is `"off"` (the
default) or `"probe_then_use"`, which needs `checkpoint_resume: true`, the
continuation made whenever a session cannot be resumed. It is read from the
policy bound to the task (`core._native_requested`), so a schema-1 record or
a project that changes its section later changes nothing for a running task.
Without the request no session is kept, no capability is asked, no command,
event or record changes, and records keep their schema.

**What an installed CLI can do** (`sessions.Capability`). Read only from
what the binary printed for `--version` and `--help` (`sessions.PROBE_COMMANDS`,
asked through `providers.probe`, whose exact list gains `claude --version`,
`codex --version` and `codex exec resume --help`; no prompt, no session),
by `OfficialCLI.resume_capability`, once per adapter, and only when every
earlier condition of the choice holds. While providers are simulated it is
unknown; tests give their own from `tests/fixtures/cli`. Each capability is
`supported` when the help shows it and `unknown` otherwise, never assumed:
noninteractive calls, resume by an exact ID, sessions kept between
processes, the step's restrictions and answer checks on the resume form, the
prompt on stdin. Observed on November 10, 2026:

| CLI, version (platform) | Resume by ID | Restrictions on resume | Answer checks on resume | Status |
|---|---|---|---|---|
| Claude Code 2.1.295 (native Windows), 2.1.302 (WSL2) | `-r, --resume [value]` | `--restricted`, `--permission-mode`, `--tools`, `--allowedTools`, `--disallowedTools` (options of the same command) | `--print`, `--output-format`, `--json-schema` | verified |
| codex-cli 0.161.0 (native Windows), 0.160.1 (WSL2) | `codex exec resume [OPTIONS] [SESSION_ID] [PROMPT]` | none: the resume form lists no `--sandbox`, `--cd`, `--add-dir` or `--profile` | `--json`, `--output-last-message`, `--output-schema` | unverified |

"Verified" means the help lists what a resume needs, nothing more: whether a
resumed print-mode call keeps those options and reports the same session has
not been confirmed with a real call. `--max-turns` is not in Claude Code's
help and is taken from its CLI reference (`agents.DOCUMENTED`), as for every
call.

**The session of a call** (`sessions.captured`). Only from the typed fields
of the CLI's own structured output: Claude's `session_id` in its
`system`/`init` and `result` lines (the headless documentation), or in the
single result of `--output-format json`; Codex's `thread_id` in
`thread.started` (`exec_events.rs` at rust-v0.160.1), which Codex prints
only with `--json`. Never from an agent's text, a tool result or another
line type. One lowercase UUID, reported the same everywhere, or none:
missing, malformed (`--session-id` "must be a valid UUID"; `codex exec
resume` takes a thread name for anything else) and contradictory values are
not used. A session is kept only for a call of a task that asked for native
resume, that was not a request for tests, whose settings keep sessions
(`sessions.durable`: Claude unless `session_persistence` is off; Codex only
with `ephemeral: false`, which PatchRondo never sets by itself), whose launch
record reached `ended`, and only where it could ever be used (`core._captures`:
never for a real CLI while `VALIDATED_PROVIDERS` is empty).

**Where it is kept.** The ID goes into the call's launch record
(`launch.json`, `reconciliation.marker(session=)`, written again at `ended`
before the end is saved) with its provider, role, attempt, CLI version and
executable digest: a private file of the run folder, beside the PIDs, never
a log, a bundle entry or a history detail. The record keeps only an opaque
reference (`AttemptRecord.session`, `S-` and 24 hex digits:
`sessions.reference`, a SHA-256 of the task, attempt, provider, role and
ID), so the state the page receives names no session. Transcripts, logs, the
command shown in the Logs tab (`<role>.command.txt`) and failure messages
mask `session_id` and `thread_id` (`sessions.mask`), for every task.

**The choice** (`sessions.select`, called by `core._native` once
`core._next_call` allowed the continuation, its brief included). The first
reason that applies keeps the checkpoint resume (`sessions.Unavailable`):
`not_validated` (a real CLI), `adapter_cannot_resume`, `not_durable`,
`session_unconfirmable` (Codex without `--json`), `no_session`,
`session_unreadable`, `session_mismatch` (the launch record's entry is not
the one the reference names for that attempt, role and task),
`capability_unknown`, `resume_unsupported`, `persistence_unknown`,
`restrictions_unverified`, `output_unverified`, `cli_changed` (another
version or executable than the one that made the session),
`settings_changed` (other frozen settings), and `options_unsupported` (the
command could not be built: `_native` builds it once without starting
anything). Every condition of a continuation still holds first: the
opt-in, the one-per-step bound (`AUTOMATIC_CONTINUATIONS`, which now counts
native resumes too; since Step 12 the rules that replaced it count them the
same way), the budgets and `sized_call`, the process tree (D4,
`WINDOWS_REAL_CONTINUATION`), no released or reconciled call, the workspace
of a review, the brief, the environment check. Quota, timeouts,
interruptions and errors are never continued, natively or not.

**The record.** A continuation of a task that asked for native resume keeps
its choice (`execution.ResumeChoice`: requested, selected, capability
status, CLI version, durable, reason), saved as attempt schema 3; a native
resume (`ContinuationMode.NATIVE_RESUME`) names, as its session, the
reference its step's last call kept (`ExecutionRecord.new_attempt` refuses
any other), and is admitted and charged as any continuation. The
`continuation_started` event gains `resume` (`requested`, `selected`,
`reason`, `capability`: fixed words). `last_call` skips a native resume that
never started, so a later run carries it out (`_due`, `_resumed`), with the
same session.

**The command** (`agents.resume_command`, given only a `sessions.Resume`
that `select` built: never from settings or custom arguments, which still
refuse `--resume`, `--continue`, `--fork-session` and `--session-id`). It is
`agents.command` for the same settings with the session added, so model,
tools, permissions, sandbox, limits and answer checks are the step's; for
Claude `--resume <id>` after `-p`, every other option of the step being one
the help lists or `--max-turns`. For Codex, `codex … exec resume [options]
<id> -` with only options the resume form lists (`--cd` dropped: the call
runs in the worktree), refused for an ephemeral session, custom arguments,
or without `--sandbox` (read-only for the reviewer). Never `--continue`,
`--last`, a fork or a second ID. `agents.command` itself is unchanged.

**After the call.** The resumed call must report the same session in its own
output (`core._confirm_resumed`); otherwise it fails with
`resume_unconfirmed` (`AttemptOutcome.UNSUPPORTED_RESUME`), its answer is
not used, and nothing else is started. A CLI that refuses the resume (an
unknown session, an option) fails that call, and `OfficialCLI.invoke` does
not start it again without the streaming options. A resumed reviewer's
answer goes through `parse_review`, `settle_review`, findings and the gate
like every review.

**What is not shown.** No real CLI was resumed: that the resumed print-mode
call of Claude Code applies its options again, reports the same session
and keeps `--json-schema`, and how Codex's resume form treats the sandbox,
are the end-of-phase validation with real providers, after which a decision
of the project's owner may fill `VALIDATED_PROVIDERS`. A resumed session
holds the earlier conversation, which the checkpoint brief would have
summarized; what the provider keeps in it is the provider's.

- Tests: `tests/test_sessions.py` (capabilities from the saved help of four
  versions, capture, references, the choice and each of its reasons, the
  command of each provider and role, the records, the adapter's refusal to
  start a resume twice) and `tests/test_native_resume.py` (runs with an
  emulated CLI that reports sessions: native continuation of the developer
  and of a Claude reviewer, a lost run carried out with the same session, an
  unconfirmed or failing resume, every fallback before launch, Codex
  ephemeral and durable sessions, no request).

### Progress signals (Step 11)

November 11, 2026. `progress.py` says what an observation window of a task
established, and how reliably, from records PatchRondo already keeps. It is
the first part of the roadmap's Progress & Stagnation Detection (decision D1
of the [audit](PHASE_2_5_AUDIT.md)): signals only. As Step 11 left it,
nothing read them; since Step 12 the adaptive policy does, below, and the
signals themselves still decide nothing.

**Two layers.** `observe(task_path, state, workspace, cfg=…, fingerprint=…)`
reads the saved state, the evidence ledger and the fingerprint of the files
(`gitops.fingerprint` with `gitops.READER`, or one the caller already took)
and returns an `Observation`; it writes nothing, takes no lock and starts
nothing. `assess(start, end)` compares two observations and returns an
`Assessment`; it is pure, so the same two observations give the same
assessment. There is no store of its own: no new record, event, key or file.

**An observation** holds typed facts only: the `Boundary` (task, iteration,
phase, fingerprint, attempt IDs given, the last attempt, ledger records read
and the ledger's head hash), each ledger record (ID, own hash, kind, result,
whether the chain trusts it and the ledger counts it, its validity and causes
from `provenance.assess` against the files then, its check, the fingerprint
it names, its criteria), each criterion as `acceptance.judged_now` judges it
against the ledger, each finding's status, owner and the records it was
reported in or rests on, the attempts of the current step (outcome, failure
kind, termination, fingerprints before and after), and the IDs of workflow
events. No agent text, session, PID, path, elapsed time, turn count or token
count is read into it. Each source is `present`, `absent` (never on record:
a task from before it), `unreadable` or, for the ledger, `partial`.

**Window.** Two observations of one task and one iteration, the end not
before the start (`WindowMismatch` otherwise): before and after a call, or
from the start of an iteration to the end of its tests or its review. A
window never mixes tasks or iterations. `Series` holds consecutive windows
of one task and only counts: `streak` (the last windows without verified
progress), `unchanged_files`, `repeated_findings`.

**Applies.** A record proves something about a boundary's files only when
the ledger counts it, its validity is `VALID` against those files, a
fingerprint was taken, and, unless it depends on no files (a decision of the
user, a check by the user recorded as independent), it names that very
fingerprint. Without a fingerprint nothing applies. A ledger at the end that
does not continue the one the start read (another ID or hash in its place, a
record the start trusted that it no longer trusts: a restart, an edit, a
ledger the state no longer anchors) is `LEDGER_DISCONTINUOUS`, and nothing in
it is compared.

**Facts** (`Change`, each with a fixed trust, `TRUST`, and at most one
signal, `SIGNAL_OF`):

| Signal | Facts | Rule |
|---|---|---|
| `VERIFIED_PROGRESS` | `CRITERION_VERIFIED`, `CHECK_FIXED`, `CHECK_ESTABLISHED`, `FINDING_RESOLVED` | A criterion not verified on the files at the start, verified on the files at the end by records that all apply, at least one of them new in the window; a check whose last result that applied at the start was `failed`, whose new result `passed`; a check with no pass on record before, whose new result `passed`; a finding that became `RESOLVED` resting on a record that counts, applies and is positive (`evidence.POSITIVE`: a review is not) |
| `REGRESSION` | `CHECK_REGRESSED`, `CRITERION_REGRESSED` | A check whose last result that applied at the start `passed`, whose new result `failed`; a criterion verified at the start whose new record that applies `failed` it |
| `OBSERVED_ACTIVITY` | `FILES_CHANGED`, `ANSWER_REPORTED`, `REVIEW_RECORDED` | The fingerprints differ, at the boundaries or before and after a call; a developer's call gave its answer (its handoff stays `REPORTED`); a review was validated and recorded |
| `UNKNOWN` | `SNAPSHOT_UNKNOWN`, `SOURCE_UNREADABLE`, `LEDGER_DISCONTINUOUS`, `CHECK_CONTRADICTED`, `CHECK_NOT_CONCLUSIVE`, `ATTEMPT_EFFECTS_UNKNOWN` | No fingerprint at the end; a source unreadable (or the ledger partial) at either boundary; records that count on the same files passed and failed one check; `error`, `blocked` or `timeout`; a call that may still run, or was released or reconciled |
| `NO_VERIFIED_PROGRESS` | every other fact explains it | Given whenever `VERIFIED_PROGRESS` is not; its basis is `UNKNOWN` when the end has no fingerprint or the ledger did not continue |

Facts that give no signal say what did not change or what is known only in
part: `FILES_UNCHANGED`, `VERIFICATION_NOT_RUN`, `CHECK_REPEATED` (passed
before and again), `CHECK_REVERIFIED` (passed again after the earlier pass
went stale: kept, not advanced), `CHECK_FAILING` (failed without a pass that
applied at the start: never a regression), `EVIDENCE_INVALIDATED` (applied
at the start, not at the end: never a regression), `CRITERION_KEPT`,
`CRITERION_LAPSED`, `CRITERION_UNMET`, `REVIEW_UNUSABLE` (a reviewer's call
whose answer could not be used: neither activity nor progress),
`FINDING_NEW`, `FINDING_REPEATED`, `FINDING_AWAITING_VERIFICATION` (an
approval left it out), `FINDING_RESOLUTION_CLAIMED` (`RESOLVED` with no
record that verifies it: `REPORTED`), `CALL_ENDED`, `ATTEMPTS_NOT_ON_RECORD`
(calls whose records left with their step). A criterion or finding source
unreadable at the start is not compared at all.

**Classification.** The first of `REGRESSION`, `VERIFIED_PROGRESS`,
`UNKNOWN`, `OBSERVED_ACTIVITY`, `NO_VERIFIED_PROGRESS` that the window has;
the signals themselves are not exclusive (a developer's call that changed
files before any check is `OBSERVED_ACTIVITY` and `NO_VERIFIED_PROGRESS`).
Each `Indication` names its basis (`VERIFIED`, `OBSERVED` or `UNKNOWN`, the
labels of `continuation.Trust`), the facts that give it, the records,
attempts and findings it rests on, and fixed words for its reliability
(`RELIABILITY`). An `Assessment` also lists the records that apply at the
end, the stale ones with their validity and causes, whether verification
ran, whether the files changed (or that it is not known) and the workflow
events of the window. `dump()` gives IDs, codes and fingerprints cut to 16
characters.

**What it is not.** No signal names stagnation: repeated activity without
verification, repeated fingerprints and repeated findings are counted and
never judged. A `CHANGES_REQUESTED` review is a workflow decision and new
findings are observations, never a regression. An approval is not progress
by itself and does not resolve a finding; the gate stays the one path to
`done`. Elapsed time, turns, tokens, the size of an answer and a provider
call that succeeded are not looked at.

- Tests: `tests/test_progress.py` (the classification on observations
  built as `provenance` judges records, each rule's failure path, windows
  and series, determinism; the adapter on a task run to its approval and a
  developer at its turn limit, observed from inside the run with the
  emulated CLI, a legacy task with a ledger only, corrupt and missing
  sources, unknown usage; nothing written, started or charged; since Step
  12, only `adaptive.py` and `core.py` import the module). 21 mutation
  protections (`progress:`).

### Adaptive decision policy (Step 12)

November 11, 2026. `adaptive.py` turns the progress signals into a course of
the workflow, for a task bound to a policy with `adaptive: true` (schema 2,
`adaptive.threshold_of`), at two points only. It is pure: it reads no file,
starts nothing and writes nothing; `core.py` saves what it returns. A task
without that policy (no `execution` section, `adaptive` off, a schema-1
record) gets no key, no event and no decision of it: `DECIDED` holds.

**Courses** (`adaptive.Course`, not `gate.Action`): `CONTINUE_ALLOWED`,
`PAUSE_STAGNATION`, `PAUSE_REGRESSION`, `DEFER_UNVERIFIED` (progress cannot
be established yet: the workflow goes on and nothing is counted),
`PAUSE_UNCERTAIN`, `NO_ADAPTIVE_ACTION`. A `Ruling` names its course, a
fixed reason (`adaptive.Reason`), the task and iteration, the state of
progress it rests on (`progress.Signal`) with its basis (`VERIFIED`,
`OBSERVED`, `UNKNOWN`), the threshold and count, the iterations of the
count, the records, findings or attempts it rests on, the findings reported
in every window of the count, what each limited budget line has left, and
fixed words of recommendation. `brief()` keeps codes, counts and IDs: no
fingerprint, path, session, PID or agent text.

**Precedence.** Every earlier layer decides first and the policy may only
refuse what they allow, never allow what they refused: the task lock and an
explicit stop; uncertain, released and reconciled attempts and their
reconciliation (Step 09); the frozen policy, settings and permissions; the
call, step and task budgets (Step 05); the ending a continuation may follow
(`execution.FOLLOWED`: quota, timeouts, interruptions, errors are never
followed); quota recovery (`recovery`, untouched); checkpoint and evidence
validity (the brief, the process tree and D4, the environment check, the
gate). Only then the policy.

**A developer's calls in one step.** `execution.next_call` keeps every rule
of Steps 07-10 and their order, and no longer holds the developer to one
continuation (`AUTOMATIC_CONTINUATIONS` is gone). After the budgets admit a
call (`sized_call`), it reads the activity of the step's calls
(`execution.call_activity`: `changed`, `unchanged` or `not_measured`, from
the fingerprints PatchRondo took before and after each call). A step whose
last `IDLE_CALLS` (2) calls each reached the turn limit and left the files
unchanged is not continued (`Declined.IDLE_CALLS`, `PAUSE_STAGNATION` with
basis `OBSERVED`: no verification runs during a step, so this is never
called a verified lack of progress or a regression). Once a continuation was
made, a call whose effect on the files was not measured is not continued
(`FILES_NOT_MEASURED`, `PAUSE_UNCERTAIN`); the first continuation after such
a call is kept, as Step 07 made it (`DEFER_UNVERIFIED`). Files that changed
are `OBSERVED_ACTIVITY`, never verified progress: they only keep a step the
budgets admit from being cut short. The profiles stay upper bounds, never
targets: a standard step makes at most two calls, a deep one three, and a
continuation's limits are lowered to what is left, never raised. The task
pauses with the failure's kind (`max_turns`) and the reason in its message,
as for every declined continuation; `continuation_declined` carries the
ruling (`adaptive`). The reviewer keeps exactly one new review after an
unusable answer (`REVIEW_CONTINUATIONS`, `LIMIT_REACHED`), whatever its
budget; a review that was read is never retried. `continuation_started`
gives `of` as the most continuations the step may make (its call budget less
one, or one new review) and, for the developer, the ruling.

**Windows of iterations.** A window is one iteration. Its start is a
`progress.Baseline` taken once, before the iteration's developer is called
and after evidence that no longer applies was invalidated (`_start_window`),
saved with `development_started`; a Resume never moves it. The baseline
keeps no copy of the ledger: the boundary, the presence of each source, how
many records the start trusted, which records applied to the files then,
the criteria and findings as judged, the attempts that had ended and the
last event ID. `Baseline.restore(end)` rebuilds the start observation from
the records the end still holds, only when the record at the start's last
position carries the start's head hash (the hash chain then fixes every
record before it); otherwise the start is unavailable and nothing earlier
is invented. Just before the review step replaces the developer's step in
the execution record, the developer step's attempts are kept as facts
(`_keep_calls`, saved with `review_started`): without them `assess` would
rightly call those calls `ATTEMPTS_NOT_ON_RECORD`. The end is observed when
the iteration ends without completing: after a review that did not approve
the code, before the next iteration, or when a check by the user failed at
validation (`_end_window`). An iteration that ends approved, blocked or at
`max_iterations` records no window.

**Counting.** `summarize` assesses the window with `progress.assess` and
gives it a cause (`adaptive.Cause`): it is counted (`verified_window`) only
when its start was kept and restored, its end observed, the files
fingerprinted, every source readable, no call's effects unknown, no
records contradict each other, no check was inconclusive, a verification ran
in it and what it verified applies to the files at its end. The count
(`streak`) is the number of counted windows without verified progress since
the last window with verified progress: verified progress sets it to 0 (also
in a window that is not counted, since its facts are verified), a counted
window without it adds one, any other window leaves it as it was. A
restart, a Resume or a reconnecting dashboard never changes it.

**Decision at the end of an iteration** (`decide`, in this order): a
regression (`REGRESSION`: something records showed met on the files at the
start fails on the files now) pauses with `regression`; verified progress
continues; a window not counted continues without counting
(`DEFER_UNVERIFIED`); a count that reached `no_progress_windows` (default 2,
bound with the policy) pauses with `no_progress`; otherwise the workflow
continues. The window, its `progress_window` event (course, reason, count,
threshold, cause, the window's records, findings and unknown facts,
fingerprints cut to 16 characters), the next iteration and the pause are
saved in one write (`ProgressHalted`, `last_error.adaptive`, the
`task_paused` event's `adaptive`): a crash before it leaves the review's
checkpoint, after it the window is never counted twice
(`AdaptiveRecord.recorded` refuses an iteration already recorded). The pause
happens once: a Resume starts the next iteration with the count kept, and
the next counted window without progress pauses again. Neither pause is a
verdict, an approval, a failed criterion or a completion; the review, the
tests and the gate still decide those, and verified progress never marks a
task done.

**The record.** `state["adaptive"]` (`adaptive.AdaptiveRecord`, schema 1):
the task ID, the baseline of the window under way, the kept calls, and each
window in order (iteration, both ends' fingerprints, ledger counts, head
hashes and attempt counts, classification, verified progress and
regression with their records, cause, whether verification ran and the
files changed, new and repeated findings, unknown facts, count). Read
strictly: another task's record, a count that does not follow from its
windows, an unknown field or value and a newer schema are refused. A record
this version cannot read pauses with `adaptive_unreadable` before any
environment check or call, is kept as it was, and a Resume while it still
cannot be read returns the saved state.

- Not done here: no strategy is changed after a pause (Phase 3), no budget,
  model, permission or sandbox is changed, and the Execution Center (Steps
  13-14) does not exist yet. A run did not detect the removal of a task's
  `adaptive` key: its count started again from its next window. Since Step 13
  the execution report said so (`ADAPTIVE_STATE_MISSING`) instead of showing
  a count; since Step 15A the run pauses before any call (see "Adaptive
  state integrity (Step 15A)" below).
- Tests: `tests/test_adaptive.py` (windows built by hand: each cause, the
  count, the threshold, regression, stale and contradictory evidence,
  findings, determinism; a kept start assessed as the start itself; the
  record's strict reading; the developer's calls and the precedence of
  every earlier rule; runs with the emulated CLI: stagnation and Resume,
  regression, validation, legacy tasks, crash before and after the window,
  an unreadable record, quota, timeout, the standard, deep and custom
  budgets, D4 asked for every continuation). Changed to the new rule: the
  deep-profile test of `test_auto_continuation` (two idle calls), one case
  of its `NextCallTests`, the reconciliation test of a continuation carried
  out at a Resume (the standard budget bounds it; it is numbered the step's
  first continuation), the native-resume count of
  `test_sessions` (now `made` and `FILES_NOT_MEASURED`), and the structure tests
  of `test_progress` and `test_execution` (new readers). 17 new mutation
  protections (`adaptive:`, 560 in all), one repointed at the reviewer's bound.

### Execution report and dashboard API (Step 13)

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
(`observed`, `unknown`, `not_applicable`: unknown is never 0, and a Codex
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

### Execution Center and execution settings (Step 14)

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

### Adaptive state integrity (Step 15A)

November 22, 2026, the first part of the release hardening. The adaptive
record (`state["adaptive"]`) is the one authority on the count of iterations
without verified progress. Until this step a run read a missing record as a
task that never had one: a task that had paused after two such iterations
was resumed, recorded its next window with a count of 1 and never paused
again, and an older copy of the record was trusted as it was. The record
cannot be rebuilt from the task's other records (they hold no complete
window: lists are bounded, fingerprints shortened, ledger heads absent), so
nothing is rebuilt. What those records can do is show that a count existed,
because they are saved in the same checkpoints as the record.

**The rule** (`adaptive.integrity(state, record, policy_known)`, pure,
called through `core._integrity`, which loads the execution record and
leaves its policy unjudged when that record cannot be read, since the run
pauses for it first). In this order:

| Code | Pause | When |
|---|---|---|
| `ADAPTIVE_RECORD_UNREADABLE` | `adaptive_unreadable` | `adaptive.load` refuses the record (Step 12) |
| `ADAPTIVE_STATE_MISSING` | `adaptive_state_missing` | No record, while a `progress_window` event, a `development_started` naming a window start, or a `no_progress`/`regression` pause (`last_error` or `task_paused`) shows that tracking began; or the task is bound to an adaptive policy and its history cannot be read or is absent |
| `ADAPTIVE_POLICY_MISMATCH` | `adaptive_inconsistent` | A record, while the execution record is missing or not bound to an adaptive policy (non-adaptive or schema 1): records PatchRondo saved never do that |
| `ADAPTIVE_ITERATION_MISMATCH` | `adaptive_inconsistent` | A window of an iteration at or past the task's (a window is recorded in the write that starts the next iteration), or a start of another iteration than the task's current one |
| `ADAPTIVE_WINDOW_DUPLICATED` | `adaptive_inconsistent` | The history records one iteration's `progress_window` more than once |
| `ADAPTIVE_WINDOWS_MISSING` | `adaptive_inconsistent` | A window the history recorded, or of an ended iteration whose start the history names, is not in the record |
| `ADAPTIVE_WINDOWS_CONTRADICTED` | `adaptive_inconsistent` | A window whose count, cause, verified progress, regression or classification differs from its event (only fields the event holds are compared), or that no event recorded |
| `ADAPTIVE_START_INCONSISTENT` | `adaptive_inconsistent` | The history says the current iteration's start was `started` or `kept`, and the record has none; or the kept start names a history event the history does not hold |

Events of another task are not this task's. A record that is present while
the history cannot be read is not judged against it (the record, read
strictly, stays the authority); a record that is missing while the history
of a task bound to an adaptive policy cannot be read is never taken for one
that never existed. The history is read only to refuse: never to count, to
allow a call or to rebuild a window, and no event is added to the loop for
it.

**Window starts named in the history.** For a task bound to an adaptive
policy, `development_started` carries `adaptive_window`: `started` (the
start was taken and kept), `kept` (a Resume found it kept), `unavailable`
(it could not be observed). `_start_window` now keeps the record even when
the observation fails, without a start, so that a task that began tracking
always has one; the window is then not counted (`baseline_unavailable`), as
before. Tasks saved before this step, whose events name no start, are read
as they were.

**Fail closed.** `core._adaptive` raises `AdaptiveIntegrity` (an
`AgentFailure`) with the problem's pause, and `core._failure` saves
`last_error.integrity` (`Integrity.brief`: the code, the iterations
concerned, fixed evidence codes), also in the `task_paused` event. It is
asked at the top of every run, after the uncertain attempts and the
execution record (Steps 04-09, 05.1) and before criteria, the budget
admission, the environment check and any call; again where the window is
started, the developer's calls kept and the window ended; and by a request
for tests. A run that pauses there starts no CLI, makes no continuation
(also one that was due), schedules no quota retry (recovery stops for a
pause that is not `quota`), charges nothing, records no window, keeps the
iteration, criteria and gate, and replaces no record. A Resume while the
same problem holds (same pause, and the same code when one was saved)
returns the saved state: no event, check or call. The check reads no
configuration, so turning the project's section off lifts nothing; a task
stays bound to its adaptive policy (`execution.governed`).

**One answer for the engine, the API and the page.** `core.resume_outlook`
asks `_adaptive_holds` for the three pauses (`waits`), and gains `refuses`:
the integrity pause a run would make before any agent call whatever the
task paused for, in `run_task`'s order (`execution_unreadable`,
`execution_record_missing`, then the adaptive problem; an uncertain attempt
is settled before them and may pause first), and `adaptive`, the problem as
a pause keeps it. The execution report takes its `ADAPTIVE_*` issues from
the same rule (`progress.integrity`, `blocker.integrity`), shows no count
for them, offers no Resume a run would refuse ("A Resume would pause
before any agent call: …"), and no longer marks them release-blocking. The
Execution tab names each code, says that no agent was called and that the
count is unknown, not zero, and keeps the code among the pause's technical
details; the header's Resume stays a secondary button whose confirmation
shows the problem first. The backend decides; the page interprets nothing.

**Crash and Resume.** The record, its window's event, the next iteration and
a pause are saved in one atomic write (`storage.atomic_text`): a write
interrupted at a window's checkpoint leaves the review's checkpoint whole,
and the window is counted once by the next run. A restart or a reconnecting
dashboard changes nothing.

**Reconciliation.** No automatic or manual reconstruction exists, and none
is offered as a button. A future manual one would need the user's explicit
decision under the task lock, a new record whose windows are proved by
records outside `state.json` (the ledger's review records and their hash
chain), never a lower count than any the history recorded, a history event
naming what was decided, and every earlier record kept.

- Not detectable from a task's own state, and not claimed: `state.json` put
  back whole as an older copy of itself (its records agree with each
  other), and a history cut back together with the record it describes. A
  task saved before this step that loses its record within its first
  adaptive iteration (no window yet, so no count to lose) is not detected
  either: its next start is taken again.
- Tests: `tests/test_adaptive_integrity.py` (24): legitimate absence (never
  run, bound at a review step, legacy, not adaptive, schema 1, another
  task's events), records valid at each point of tracking, every code built
  by hand, the check reading the state only; with the emulated CLI, a lost
  record and seven inconsistencies paused before any check or call with
  every record unchanged and idempotent Resumes, the count kept when the
  record is put back and the gate completing, the project's section turned
  off, a record lost before its first window and a start lost from it, a
  task saved before starts were named, starts never observed, every saved
  checkpoint of a run judged sound, verified progress starting the count
  again, an interrupted checkpoint write, a continuation and a quota retry
  that were due, a request for tests; the report and the outlook agreeing
  with the engine for each problem. Hand-built report states and the
  `regression` fixture now save each window's event, as the engine does;
  the `rolled_back` fixture and browser checks of the `execution` scenario.
  22 new mutation protections (`adaptive:`) and two `report:` ones pointed
  at the shared rule (602 in all).

### Execution record integrity (Step 15B.1)

November 22, 2026, the second part of the release hardening. A task that
first started a step while execution was enabled is recorded until it ends
(Step 05.1): its policy and its task budget are in `state["execution"]`,
and a later step that found no record would open a new one with fresh
budgets (section on) or run without any (section off or removed). Step 05.1
refused a task without a record whose `runs` held attempt folders; it did
not look at the history, where every recorded call leaves its events. A
record lost together with its folders therefore made a recorded task a
legacy one, while the execution report, which read `attempt_started`
events, already said `EXECUTION_RECORD_MISSING`.

**The rule** (`execution.record_lost(state, on_disk)`, pure; through
`core._record_lost(path, state)`, which adds what `core._on_disk` finds in
the task's runs). None for a state with a value under `execution` (whether
it can be read is `execution.load`'s to say: `execution_unreadable`).
Otherwise a `Lost` with the codes of what shows that the task had a record,
in this order, and the attempt IDs its history names:

| Code | Shown by |
|---|---|
| `attempt_events` | An event of the task (`task_id` equal to its ID) only a recorded call writes, naming an attempt ID exactly as `execution.attempt_id` writes it: `attempt_started`, `attempt_ended`, `attempt_released`, `attempt_reconciled`, `continuation_started` (`attempt`), `continuation_declined` (`after`) |
| `execution_pauses` | A `task_paused` event whose reason the engine gives only from a readable record: `budget_exhausted` (also a step's first call, before any attempt), `attempt_uncertain`, `attempt_reconciled`, `attempt_folder_exists`, `attempt_limit_reached`, `execution_policy_missing`, `no_progress`, `regression` |
| `progress_windows` | A `progress_window` event with an iteration (only a policy bound in a record has windows) |
| `history_unreadable` | A history that is not a list: it cannot show that the task was never recorded |
| `attempt_folders` | An attempt folder in the runs (`runfiles.attempts`), as Step 05.1 |
| `draft_launch_records` | `runs/iteration-NNN/test-draft-KK/launch.json`: `core._mark` writes launch records for recorded calls only |
| `runs_unreadable` | Runs that could not be looked at (an `OSError`), as Step 05.1 |

Not evidence: ordinary step, test, review, request-for-tests and recovery
events; pauses any task makes; `execution_unreadable` (a value under the
key is not shown to be a record PatchRondo saved) and
`execution_record_missing` (a pause is not the evidence it was made from:
an earlier transient error reading the runs would otherwise hold forever);
events of another task, without a task, or of 0.1; a missing history key;
attempt IDs that are malformed, out of range or not canonical. The history
has no hash chain; its events are trusted as the state that holds them is,
and the rule only refuses, so a forged event can block a task, never open
a budget.

**Where it runs.** `core._require_record` is unchanged in place: in
`run_task` right after `_settle_attempts` (an uncertain attempt needs a
record, so none exists without one) and before `_adaptive`, criteria, the
budget admission, the environment check and any call; in `draft_tests` at
the same point. A manual Resume, the dashboard's Run/Resume (a `patchrondo
run` process), an automatic retry of `recovery.supervise` (after
`recovery.admit`, which plans no budget check without a record) and the
CLI reach it the same way. Continuations (`_continued`, `_next_call`,
`_due`), crash reconciliation and admission load the record and are only
reached after it. The pause is `execution_record_missing` (unchanged kind),
raised as `ExecutionUnbound` with the `Lost`; `core._failure` saves
`last_error.integrity` (`Lost.brief`: `code` `EXECUTION_RECORD_MISSING`,
`evidence`, up to 100 `attempts`), also in the `task_paused` event. No
record, policy or budget is opened; no attempt ID or folder is allocated;
nothing is deleted, moved or rewritten; the iteration, phase, criteria and
gate stay as saved. A Resume while the rule still holds returns the saved
state (no event, check or call).

**One answer for the engine, the API and the page.** `core.resume_outlook`
computes the rule once: `record_missing`, `refuses`
(`execution_record_missing` before the adaptive problem, in `run_task`'s
order), `waits` for that pause, and `lost` (the brief). The execution
report asks `execution.record_lost` on the state even when no outlook is
given (the runs are then what was not checked), sets `record.state`
`missing` and `record.evidence` (a field added within version 1, `[]`
otherwise), keeps the mode `unavailable` and the budgets `unavailable`
with the reason (unknown, not zero, never available in full), keeps
`progress.state` `unavailable` (whether the task had an adaptive policy is
not known; also for a record that cannot be read), reads the
saved diagnosis into `blocker.integrity` (with `attempts`), and offers no
Resume. The Execution tab words each evidence code (`RECORD_EVIDENCE` in
`static/js/tasks.js`), names the calls on record, says that nothing was
started and that the budget is unknown; the header's Resume stays a
secondary button whose confirmation shows the problem first.

**Not detected, and not claimed.** A rollback that removes the execution
record together with every recorded event of the history and every attempt
folder and launch record leaves nothing independent of the state to tell
the task from one never recorded (Step 15A's whole-`state.json` rollback is
the same limit). No reconstruction exists: a future manual one needs the
user's decision under the lock, charges and policy proved outside
`state.json`, never fewer charges than recorded, and its own event.

- Tests: `tests/test_record_integrity.py` (21): the rule on hand-built
  states (legacy events, a value under the key, every recorded event and
  pause, other tasks, invalid IDs, an unreadable history, disk codes, read
  only, bounded); with the emulated CLI, the original vulnerability (the
  record and the attempt folder removed after a recorded developer call,
  the project's section unchanged, off, removed or wider: paused, no call,
  no environment check, no record, idempotent), folders alone, a reviewer
  attempt, a step changed since, earlier iterations with the adaptive
  record kept, an automatic continuation, a recorded request for tests
  found by its launch record or its history, a quota retry, a task never
  recorded with flat logs and a request for tests, a configured task never
  started and a valid record unchanged, a corrupt record, an unreadable
  history; the outlook and the report before and after the pause. The
  `record_missing` fixture and browser checks of the `execution` scenario.
  14 new mutation protections (`record:`), two earlier ones pointed at the
  new code (616 in all).

### Stopping a run from the dashboard on native Windows (Step 15B.2)

November 25, 2026, the third part of the release hardening. On POSIX the
dashboard's Stop sends SIGINT to the verified run, as Ctrl+C in its
terminal would (`App.stop_run`, unchanged). On native Windows it was
refused: the run is started detached (`CREATE_NEW_PROCESS_GROUP`, its own
console group), so no Ctrl+C reaches it, and the job object of each
supervised agent call (Step 09) is created and owned by the run, another
process than the dashboard. The dashboard holds no handle to it, and
taking one from a PID (or terminating a PID) would trust a number that may
already belong to another program.

**A request the run carries out itself** (`control.py`). A `patchrondo run`
or `--draft-tests` process on native Windows draws a random run ID (`R-`
and 16 hex digits), names it in its attached marker
(`runinfo.attached(run_id=)`, beside its PID and start identity) and in
the events that start its work (`run_started`, `test_draft_started`:
`run`), and starts `control.Watcher`, a thread that looks for
`<task>/control/stop-<run ID>.json` every 0.1 s. The dashboard writes that
file (`control.request_stop`, atomically and once: `os.rename` refuses an
existing file) only when every check holds (`control.availability`):

| Check | Code when it fails |
|---|---|
| Runs advertise a channel and the dashboard uses it: native Windows, `PATCHRONDO_DASHBOARD_STOP` not `0` | `switched_off` |
| A marker whose process is alive with the identity it recorded (`procinfo.state`: a recycled PID is another instance) | `no_active_run` |
| The lock's PID and identity are those of that marker (or, without the lock, the task waits for a planned retry and the marker's run waits with automatic resume) | `runner_unverified`, `run_starting` |
| The marker names a run ID | `no_control_channel` |
| While the run holds the lock, the task has an execution record (its agent calls are supervised) | `not_supervised` |
| Every process file of the task's runs that names its tree names a kill-on-close job object owned by that run; an agent's process file without a tree is a call no job holds; a file that cannot be read | `call_not_held`, `owner_mismatch`, `process_file_unreadable` |
| The page named this run (`run_id` in the request body, from the runtime it showed) | `run_not_named`, `stale_run` |
| No request of this run is pending (a refused one may be asked again) | `stop_requested` (the current status is returned, nothing written) |

The request names the task, the run, the request (`SR-` and 12 hex
digits), and the PID and identity the dashboard verified; the body of the
API names only the run ID. The watcher refuses (`request_mismatch`) a
request whose version, kind, task, run, PID or start identity is not its
own, reads each request ID once, and calls `process.request_stop`.

**In the run** (`process.py`). The run's processes are listed while they
run (`_register` to `_release`, under one lock with `request_stop`, so a
job handle is never used after it is closed). `request_stop` refuses
(`CALL_NOT_HELD`, nothing changed) while a process held by no job object
runs; otherwise it sets the run's stop and asks each job object the run
holds to terminate its processes (`TerminateJobObject`; a refusal is
`TERMINATE_FAILED`: the call goes on until it ends or reaches its time
limit). That answer is not proof. The call's own thread, whose wait ends
when the job is terminated, raises `Stopped` (a `KeyboardInterrupt`, so
every layer handles it as Ctrl+C) and confirms the end as a timeout does:
the job seen with no running process (`_terminate(confirm=True)`, also for
a test command's job), or the stop is unconfirmed (`kill_refused`, the
attempt `UNVERIFIED`, held by Step 09 at the next Resume). A process that
had not started yet never runs: `_spawn` refuses before its launch record,
`_register` stops one created as the stop was accepted, and a supervised
process still suspended is stopped before it is resumed. A call that ended
by itself as the stop arrived is an interruption too; a failure raised
while the run stops becomes the stop. On POSIX (where the dashboard keeps
the signal) a process group is never signalled from here: its call ends by
itself and the next boundary stops the run.

**Boundaries.** From then on the run starts nothing: `core._attempt` raises
before an attempt is admitted, saved or charged (so no automatic
continuation of either role, no native or checkpoint resume and no request
for tests), and every process (agent, test command, probe) is refused by
`_spawn`. The wait for a planned retry ends at once (`process.stop_sleep`,
which the CLI passes to `recovery.supervise`), and the supervisor never
waits again after a run that returned with a stop accepted: the plan stays
saved, as after Ctrl+C. A stop arriving during a checkpoint write lets it
finish (nothing is raised asynchronously); one arriving during completion
lets the gate's completion stand (it starts no process). The pause is the
existing `interrupted`, with `last_error.stop` and the `task_paused`
detail `stop` (`reason` `dashboard_stop`, the run and request IDs); a
request for tests keeps the consent pause and saves the stop in
`test_draft`. The stopped attempt keeps its ID, outcome `INTERRUPTED`,
termination `STOPPED` or `UNVERIFIED`, and its single charge; no answer is
used and no review is read, so nothing is approved and the gate decides
nothing new.

**How it ended** (`stop-<run ID>.answer.json`, written by the watcher
only): `accepted` (with `terminate_failed` when the job refused), or
`refused` with its code; then, when the run ends, `ended` with an outcome:
`stopped` (every stopped process shown ended and the task paused),
`tree_unconfirmed` (one was not, or the record holds the call as
uncertain), `finished` (the run reached its end before the stop could
act), `state_running` or `state_unreadable`. `control.status` reads the
request of the run that holds the task or, when none does, of the run the
latest `run_started` names, and gives the conceptual state:
`STOP_REQUESTED` (written and not read yet, or accepted and ending),
`STOPPED`, `STOP_UNCONFIRMED` (also a run gone without its final answer,
and a `stopped` answer while the record holds the call as uncertain: the
run's word never outweighs the record), `STOP_REFUSED`, `ALREADY_STOPPED`
(the named run had ended, or ended before the stop). A later run without a
channel hides an earlier stop. A run already asked is answered where its
stop stands, never refused, also between its release of the lock and its
own end, while its marker still lives (found by the browser check: a second
request in that window was refused as a run that is starting).

**API and page.** `POST …/stop` takes `{"run_id": …}` (any other key is
refused); it answers `202` with `{"stop": …}` while the stop is on its way
(after waiting up to 3 s for the run's answer), `200` once it stands, and
`409` with `code` `stop_refused` and the `reason` code when it is not
requested; POSIX keeps its answer (`signalled`). `runtime.stop` (`via`,
`available`, `why`, `explanation`, `run_id`, `status`) and `can_stop` come
from the same checks; the execution report's `stop` action carries
`stop_via`, `run_id`, `stop_code` and `stop_status`. None holds a PID, an
identity, a job or a launch record. The header's Stop and the Execution
Center send the run ID the page shows, behind the usual confirmation and
the busy guard; they show *Stopping…* while requested, the backend's
sentence for every other state, the codes only under *Technical details*,
and an unavailable Stop with the backend's reason.
`about.platform.stop_supported` is true on native Windows unless the
channel is switched off.

**Supported and not.** A run started by this version on native Windows,
while it waits for a planned retry (any task), or while it works on a task
with an execution record whose current calls are held by kill-on-close job
objects (and test commands held by a job of their own). Not: a run of an
earlier version or with the switch off, a task without an execution record
while it works (its agent calls are held by no job), a call whose job
could not be made (`child_only`), a lock or marker that cannot be
verified. The run refuses a stop it cannot carry out safely; the dashboard
never falls back to a PID.

**Limits.** The channel is a file in the task's private folder: any process
of the user's account can write it, as it can write `state.json`; it is
not an authentication against the user's own processes. A job handle that
another program duplicated keeps the job open, and nothing then confirms
the end (`STOP_UNCONFIRMED`). Real Claude Code and Codex have not been
stopped this way (no authorized real call). WSL2 and the dashboard on
POSIX are unchanged.

- Tests: `tests/test_dashboard_stop.py` (41; 5 need a job object and run on
  native Windows only): real process trees (the provider, a child, a
  grandchild, an unrelated heartbeat that goes on, a slow start, a natural
  end at the same moment, a stop before any call, repeated requests, a call
  no job holds, a job that refuses termination or cannot report its
  processes, a failure while stopping); the watcher (each field of a
  request, once per request, refusals, outcomes); the dashboard's checks
  (identity and recycled PIDs, the lock, the channel, a task never recorded
  working or waiting, process files, the switch, stale and unnamed runs,
  writing once, status from every answer); the engine with the emulated CLI
  (during development and review, between them, before a continuation,
  during a planned retry's wait and after a quota pause, before a request
  for tests, during a checkpoint write, an unconfirmed end held by Step 09,
  a lost execution or adaptive record still refused); a real `patchrondo
  run` started and stopped by the dashboard in another process. The `stop`
  scenario of `tools/ui_e2e.py`. 21 new mutation protections (`stop:`), one
  earlier one pointed at the new code (637 in all).

### Task-lock recovery and the status of an ending run (Step 15B.3)

November 25, 2026, the fourth part of the release hardening. Invariant: no
recovery or cleanup lets a second run start while the previous run, or a
process it recorded, may still be active.

**Who owns what.** `storage.TaskLock` is the one lock manager: it creates
`.run.lock` (a run of `run_task`, `draft_tests`, the recovery supervisor's
journal write, the dashboard's own short operations) and removes it on
exit; with `force` (`--unlock`, explicit, never automatic) it removes a
lock left behind, under the rule below. `runinfo.attached` writes the run's
marker (`attached/<pid>.json`, PID, start time, run ID) and removes it on
exit; `runinfo.processes` removes the marker of a process shown gone
(display state only, never the lock). `process.py` and `core._mark` write
and remove the process files and launch records of each call;
`core._settle_attempts` and `reconciliation.assess` settle a call after a
crash; `control.Watcher` (the run) carries out a stop request, which only
the dashboard writes. Nothing removes a stop request.

| Moment | Lock | Marker | Process file / launch record |
|---|---|---|---|
| Run starts | absent | written (no `lock` stage) | — |
| Lock taken | created whole (temporary file, then link or rename), names PID, start time, task, run ID | `lock: held` | — |
| Agent call | held | held | written before the CLI runs; `ended` before the file is removed |
| Run pauses or ends | removed | `lock: released` until the process exits | none left |
| Run crashes | left | left (removed by the dashboard once the process is shown gone) | left with the call's identity and its job's name |
| `--unlock` | removed only if `check_lock` says so, the very bytes checked, one `--unlock` at a time | untouched | untouched (only read) |
| Resume after it | taken | — | the run reconciles or pauses (`attempt_uncertain`, `attempt_reconciled`) before any call |

**The rule** (`storage.check_lock`, read only). Each process file of the
task's runs: unreadable is `METADATA_UNREADABLE`; with an identity, by
`procinfo.tree_state`; without one, by the rule of earlier versions
(`may_run`: its PID, which on native Windows never shows it gone). Then the
run the lock names:

| What the lock and the system show | Runner | Verdict | Removed |
|---|---|---|---|
| Lock unreadable, empty, not a file, no valid PID | `unreadable` | `METADATA_UNREADABLE` | no |
| Lock names another task | `other_task` | `METADATA_UNREADABLE` | no |
| Native Windows, no start time on record | `no_identity` | `METADATA_UNREADABLE` | no |
| A process file unreadable | (any) | `METADATA_UNREADABLE` | no |
| The PID is alive with the recorded start time (POSIX: alive, not shown recycled); or this process | `running`, `this_process` | `ACTIVE_RUN` | no |
| Native Windows: the system did not say (access refused, no start time readable) | `unverified` | `PROCESS_TREE_UNCERTAIN` | no |
| Runner gone, a recorded process shown running or not known | `ended`, `pid_reused` | `PROCESS_TREE_UNCERTAIN` | no |
| Runner gone, every recorded process gone, the state says a run or a call was going on (status `running`, an attempt without an end, an unreadable state or record) | `ended`, `pid_reused` | `ORPHANED_LOCK` | yes; the next run reconciles before any call |
| Runner gone (its PID now another program's), every recorded process gone | `pid_reused` | `IDENTITY_MISMATCH` | yes |
| Runner gone (no process with its PID), every recorded process gone | `ended` | `VERIFIED_ENDED` | yes |

On native Windows the runner is gone only when `OpenProcess` reports no
such process, the process has exited, or it runs with another creation
time (`procinfo.state`); `pid_reused` when a process with that number runs
now. POSIX keeps the earlier rule (`_alive`, `_recycled`), except that an
unreadable lock is no longer removed: since the lock is created whole, an
unreadable one is corruption or a partial write of an earlier version, and
what it names is unknown. `UnlockRefused` carries the check; its message
(the CLI's output) names the verdict, the run ID, what is known of the
runner, each process file as a path inside the task and the next step,
never a PID. Removing a lock never settles a call, never resets a budget
and never replaces a record: the run that follows decides as any Resume,
with Steps 09, 15A and 15B.1 first.

**Named job objects.** `process._Job(named=True)` (every supervised call)
names its job `Local\PatchRondo-job-` and 32 random hex digits, refused when
that name already exists, and the process file and launch record keep it
with the session (`job`, `job_session`). `procinfo.tree_state`, once the
leader is gone and the owner is not shown running, asks the job
(`procinfo.job_state`, `OpenJobObjectW` with query access only, the handle
closed at once): not found (`ERROR_FILE_NOT_FOUND`) is `job_closed` (its
last handle closed, so the system stopped everything in it: the job was
set to do that and read back); found, `ActiveProcesses` 0 is `job_empty`,
more is `job_running`; another session (`ProcessIdToSessionId` differs: a
`Local\` name is looked up in the caller's session), an invalid name or an
error is `UNKNOWN`. A record without a name keeps the earlier inference
(the owner gone, so the job closed). This closes the case the Step 15B.2
limits name: a handle duplicated by another program keeps the job and its
processes alive, and the check now sees it.

**An ending run.** `TaskLock` notes `lock: held` and `lock: released` in
the marker of its own process (`storage._note`, best effort; a process
without a marker writes nothing). `runinfo.runtime` shows a live process
whose marker says it took the lock, while no lock exists and the status is
not final or a planned retry, as `exiting` ("Run ending", active, not
startable); one that never took it stays `starting`. The dashboard refuses
a start beside an ending run, `control` answers `run_ending` (a request
from the page that named that run is answered `ALREADY_STOPPED`
`finished`, nothing written), and "Stopped" still needs the run's final
answer. Markers of earlier versions have no stage and read as before.

**What the page is told.** `runinfo.runtime` holds no PID: the lock gives
`since`, `holder` and `run_id`, each process its state, `owned`,
`auto_resume` and `lock`; `unverified` is a count; a stale lock carries
`check` (`LockCheck.public`: verdict, removable, runner, run ID, process
files and codes). The POSIX Stop answers `{"signalled": <count>}`, the
start answer names no process, `recovery_wait_started` no longer records
the waiting process's PID, and `App._public_state`/`_public_event` leave
`supervisor_pid` out of saved events sent to the page (`state.json` keeps
them). The CLI's `release-attempt` diagnosis still names the PID of the
process file it refuses: the operator checks that process.

**Stop request files.** The dashboard writes only into a plain
`control` folder (`control._folder`: a link, a junction or another reparse
point there is refused with `control_folder_unsafe`), only to
`stop-<run ID>.json` with a validated run ID, never replacing a request the
run has not refused; the run writes its answer only into a plain folder.
The run validates the task, run ID, PID and start time itself. A request of
a run that is gone is never read by another run (each reads only its own
ID) and is never removed. The boundary is the user's account: another
program of that user can write these files and open the job by its name,
as it can change `state.json`.

**Limits.** A legacy or unsupervised agent call named by its PID alone
still keeps the lock on native Windows (nothing can show it gone); so does
a lock written without a start time there. A job of a run started in
another logon session is not looked up (`job_other_session`). A real
Claude Code or Codex call has not been held, stopped or recovered this way
(no authorized real call). A run that itself runs inside a job object
(nested jobs) was exercised on Windows 11 with real processes; Windows
versions without nested jobs were not.

- Tests: `tests/test_lock_recovery.py` (52; 6 need native Windows, 2 need
  POSIX): every verdict, the native Windows rule with the system's answers
  fixed (runs everywhere), a live runner, a runner gone, a recycled PID, a
  missing start time, unreadable and foreign locks, unreadable process
  files, a live agent after its runner, an unconfirmed job, read-only and
  repeatable checks, a lock seen only whole, the turn of `--unlock`, a lock
  changed after its check, two `--unlock` at once, a stop request of a lost
  run, the marker's stages and `exiting`, an ending run and the Stop, a
  link in place of `control`, named jobs and another session, a duplicated
  job handle and a run inside an outer job with real processes, the engine after an unlock (a lost call
  reconciled with no call or charge, a lost execution or adaptive record
  still refused, a task never recorded), and what the dashboard is told.
  29 new mutation protections (`lock:`, `status:`, `privacy:`, `stop:`),
  two earlier ones pointed at the new code (666 in all).
