[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 0.3 record boundaries

The functionally implemented Phase 1 of [0.3](../ROADMAP.md) joins four records
with different responsibilities. The package metadata remains 0.2.1.

| System | Owns | Boundary |
|---|---|---|
| Acceptance Task Contract | Versioned criteria, capabilities, code approval and completion | Rejudges required criteria against intact ledger evidence; saved statuses and a developer's claims do not verify them |
| Structured Review Findings | RF identity, checked links, ownership and status across reviews | Records problems; decides no verdict or pause; omission or code approval never proves resolution |
| Structured Workflow Events | WE identity, checkpoint history and bounded references | Describes orchestration; explicit truncation; never proof of success. Integrity checks can refuse unsafe recovery |
| Evidence Ledger | Append-only, hash-chained records and invalidations | Determines what counts as evidence; not a signature or an atomic transaction with state.json |

The first three are saved at state checkpoints; ledger writes occur separately.
Legacy reads and crash/Resume coherence are covered by `tests/test_coherence.py`.
The activity journal only observes CLI output and is outside these decisions.
Sections [14](evidence-engine.md#14-acceptance-criteria-capabilities-and-evidence) and
[15](history.md#15-workflow-history) give the detailed contracts. Sections
[16](verification.md#16-verification-runner), [17](provenance.md#17-provenance-and-invalidation) and
[18](acceptance-gate.md#18-acceptance-gate) describe the implemented runner, the provenance
and invalidation of its evidence and the acceptance gate that decides
completion, and section [19](bundles.md#19-verification-center-and-evidence-bundles)
the page and the export that show them, of the separate 0.35 proposal.
[Execution records](execution.md) preserve attempts and budgets for opted-in tasks. The [adaptive policy](progress.md) uses progress signals to pause on verified regression or repeated lack of progress.

![Criteria and evidence feeding orchestration and the completion decision](../assets/patchrondo-records.svg)

## 1. Components

| Module | Responsibility |
|---|---|
| `cli.py` | CLI parsing, user input validation, project resolution, `init/new/run/resume/status/report/criteria/evidence/authorize/release-attempt/bundle/list/projects/index/search/ui/doctor` commands; omitting the command opens the interface |
| `core.py` | Deterministic state machine and completion criteria; configuration and task-override validation; the operations a person has on a task's criteria |
| `acceptance.py` | The acceptance criteria of a task as typed records: classification by fixed rules, planning against the detected capabilities, verification against the evidence ledger, the settling of a review, the results of the task |
| `capabilities.py` | What each executor of a task can do (developer, reviewer, PatchRondo itself, the user), read from settings and from the computer; nothing is started |
| `evidence.py` | The evidence ledger of a task: append-only, hash-chained records of commands, reviews, checks by the user and decisions; invalidation and integrity; the one executor allowed to write each kind |
| `verification.py` | The verification runner: the project's configured checks (tests, build, static analysis, repository checks), run by PatchRondo, judged from their exit code or JUnit XML report, each result recorded in the ledger as it ends |
| `provenance.py` | Whether a record of the ledger can still be used (`VALID`, `STALE`, `INVALID`, `UNKNOWN`) and why, apart from its result; the invalidations that put it on record; what the reviewer and the developer are told about it |
| `bundle.py` | Evidence bundles: a portable ZIP of what was recorded about one task (summary or detailed), read from one coherent view of the state and the ledger; and the check of such a file without extracting it |
| `findings.py` | The findings of a task's reviews: an ID for each problem that it keeps across iterations, links by fixed rules only, and its history; it decides nothing |
| `history.py` | The workflow history of a task: versioned events with an ID each, saved with the checkpoints, naming ledger records, findings and criteria; integrity checks may refuse recovery based on these events |
| `trajectory.py` | Read-only view of the runs of a task, from its history: steps, calls, what each reported, and what does not hold together. The engine never reads it |
| `gate.py` | Completion decision based on current evidence and protections |
| `execution.py`, `runfiles.py` | Attempt lifecycle, budgets and safe transcript paths |
| `adaptive.py`, `progress.py` | Progress observations, decisions and consistency checks |
| `reconciliation.py`, `control.py` | Process diagnosis and targeted Stop requests |
| `sessions.py`, `continuation.py` | Session eligibility and bounded continuation briefs |
| `execreport.py` | Read-only execution views |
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

---

[Next · 2. Invariants](orchestration.md)
