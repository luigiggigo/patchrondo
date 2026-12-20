[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 7. Interface and demo lifecycle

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

---

[Next · 8. Quota recovery](quota-recovery.md)
