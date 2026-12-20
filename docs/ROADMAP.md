# Roadmap

## Versions and evidence

| Series | Status | Scope |
|---|---|---|
| 0.2.1 | Published experimental source; current package metadata | Environment check, repairs, agent settings and the dated maintenance history |
| 0.3.0 | In development; not a tagged release | Task Contract and adaptive controls implemented. Live calls blocked during isolation work |
| 0.35 | Separate Evidence Engine proposal | Verification runner step implemented in `753d957`; provenance and invalidation step and acceptance gate step implemented (November 4, 2026); Verification Center and evidence bundles implemented (November 5, 2026); remaining proposal not completed |

[Operational status](STATUS.md) explains what works in this source. The [publication record](PUBLISHING.md) separates historical GitHub observations from package metadata. [Validation](REVIEW.md) is revision-specific.

## Current priority — Phase 2.5, Step 15D

The target for 0.3 is a task that both developer–reviewer pairings can
complete with current evidence and within budget. **Live validation is
blocked.** Measurement work can proceed with scripted providers.

1. Define how to qualify a CLI for a specific platform, executable, role,
   policy and project. Recheck effective tools if settings change.
   Keep the default refusal for unknown or unverified combinations.
2. Follow the [validation criteria](validation/provider-validation.md)
   before any authenticated trial. Obtain explicit authorization for each
   campaign and separate consent for executing fixture tests. No current
   flag bypasses the block.
3. On native Windows and WSL2, record CLI versions and outcomes for
   Claude → Codex and Codex → Claude. Check developer writes, read-only
   review, test drafting, interruption and permitted continuation. Record
   refused or unexercised paths separately.
4. Require a completed fixture with a passing gate, verified required
   criteria and recorded budget use for each pairing and platform.
   Decide which combinations qualify before considering a release.

## Requirements before a 0.3 release decision

- Confirm the 0.3 scope against the implementation record below. Keep
  unfinished Evidence Engine proposals and Phase 3 outside this release.
- Verify CI for the exact candidate commit and review applicable browser,
  reliability, recovery, compatibility and crash/Resume checks.
- Confirm review outcomes per criterion, RF links, live activity and agent
  settings against named CLI versions with explicitly authorized real runs,
  and document remaining limits. Missing live validation blocks release.
- Review publication scanner findings and source/package contents, then make
  an explicit version, tag and release decision. No date is assigned.

## Proposal — Phase 3: measured autonomy, verified memory, Strategy Recovery

Steps 01 and 02 were completed on December 20, 2026: an audit of the source,
a gap matrix and a storage decision, in the [Phase 3 audit](phase3/audit.md).
They change no behavior. Steps 03 and 04, the run ledger, followed the same
day: [what the events hold](architecture/history.md#runs-and-what-their-calls-used)
and the first evaluation cases. They use scripted agents, so the usage and cost
of a real call have not been observed through them. The remaining steps are not
implemented. Strategy Recovery, project memory and an evaluation runner do not
exist in the source.

| Increment | Scope | Needs a real provider |
|---|---|---|
| 1 — Run ledger (implemented) | Provider, effective model, CLI version, run identity, usage, estimated cost and retrieval references in the existing events; a read-only view of each run | No |
| 2 — Diagnosis | One mapping from the existing failure vocabularies to blocker classes; a stagnation ruling recorded without acting for tasks that did not opt in | No |
| 3 — Evaluation Lab | Compare a baseline and candidate on the same fixtures and budgets | Only for agentic cases |
| 4 — Strategy Recovery | Catalog, signature, selection and switch limit, off by default | To measure its value |
| 5 — Project memory | Project-scoped memories with provenance and a write gate, off by default | To measure its value |
| 6 — Views | Show evaluation results, strategy choices and memory sources | No |

### Comparison metrics

Start with the [observed cases](phase3/audit.md#5-observations). Save a
baseline before changing strategy or enabling memory. Compare one change at
a time on the same revisions, including held-out tasks. Report verified
completions per task attempted, false completions against independent
fixture expectations, regressions, stagnation, iterations, elapsed time
and tokens per verified completion. Keep unavailable usage and ratios with
zero denominators unknown. Scripted results measure orchestration only.

### Proposed milestones

| Target | Decision point |
|---|---|
| 0.4.0 | Run records, diagnosis and a reproducible evaluation baseline |
| 0.5.0 | Measure Strategy Recovery against that baseline |
| 0.6.0 | Measure memory separately and verify project isolation |
| 1.0.0 | Review stability over repeated real workloads and supported platforms |

These are planning targets. The separate 0.35 label identifies the original
Evidence Engine proposal. Its implemented parts already inform the 0.3
workflow. Remaining ideas have no assigned release.

## Implementation record

### Provider isolation and remaining work

The November 26 Step 15C.1 campaign uncovered a capability issue. Step 15C.2A blocks real inference and configuration calls pending effective isolation. See the [provider assessment](validation/provider-validation.md) for the evidence and criteria for revalidation.

Implemented on December 20, 2026:

- Step 15C.2B: the environment check probes a Codex developer's sandbox on native Windows and offers one confirmed change of the task's access list.
- Step 15C.2C: Claude turns are counted from the responses of the API.
- The inventory 15C.2A asked for, without a model: Codex commands switch off plugins, connectors, delegation and web search, Claude must start with the tools of its role, and `tools/provider_inventory.py` measures both.

## 0.3.0 — Phase 1: functionally complete

| Increment | Implemented scope | Code and evidence |
|---|---|---|
| Step 1.1 — Acceptance Task Contract | Persistent, versioned criteria; code approval separate from completion; ledger-based verification; legacy tasks | `acceptance.py`, `capabilities.py`, `evidence.py`; `tests/test_acceptance.py` |
| Step 1.2 — Structured Review Findings | Persistent RF IDs; checked links across reviews; OPEN and PENDING_VERIFICATION; no automatic resolution | `findings.py`; `tests/test_findings.py` |
| Step 1.3 — Structured Workflow Events | Versioned WE IDs; references; checkpoint persistence and Resume; explicit truncation | `history.py`; `tests/test_history.py` |
| Step 1.4 — Phase 1 Integration | Consistency of all four records; legacy and crash/Resume coverage; readable UI and reports | `tests/test_coherence.py`, `report.py`, dashboard history and review views |

These are implemented capabilities, not a claim that every test passed on
every platform or that authenticated providers confirmed the new formats.
[Changelog](../CHANGELOG.md#030--unreleased) preserves each dated increment;
[architecture](ARCHITECTURE.md#03-record-boundaries) explains the boundaries.

## 0.3.0 — Phase 2.5 implementation history

Phase 2.5 contributes progress detection and stagnation control to 0.3. A finding omitted by a later review still lacks individual proof of resolution. Strategy changes remain outside the implemented policy.

Progress signals implemented on November 11, 2026, as Step 11 of the Phase
2.5 Adaptive Agent Execution plan, whose PR 03 delivers this phase (decision
D1 of the [audit](PHASE_2_5_AUDIT.md)): `progress.py` reads a task's
fingerprint, ledger, criteria, findings and attempts and says, with its
basis, whether a window established verified progress, observed activity,
no verified progress, a regression or nothing reliable. See
[architecture section 20](ARCHITECTURE.md#progress-signals-step-11).

Stagnation control implemented on November 11, 2026, as Step 12 of the same
plan: for a task bound to an adaptive execution policy, `adaptive.py` counts
iterations verified without verified progress and pauses at
`no_progress_windows`, pauses on a regression that records show, and lets a
developer's step go on after its turn limit while its calls change the files
and its budget admits them. It changes no strategy, budget, model or
permission. Step 14 adds the Execution Center. See
[architecture section 20](ARCHITECTURE.md#adaptive-decision-policy-step-12).

Execution reporting implemented on November 21, 2026, as Step 13: a
read-only report of each task's attempts, budgets, continuations, progress
windows and blocker, in `report.md` and through the dashboard API, for the
Execution Center page delivered in Step 14. A missing adaptive record is
reported, not hidden; the run still started its count again, a
release-blocking item for the hardening of Step 15 (removed by Step 15A).
See
[architecture section 20](ARCHITECTURE.md#execution-report-and-dashboard-api-step-13).

Execution Center implemented on November 22, 2026, as Step 14: the task's
Execution tab shows that report (attempts, budgets, progress, the pause and
the actions the backend carries out), and Settings → Execution edits the
project's section through the backend's validation. It changes no decision,
budget or policy of a task. The missing-adaptive-record restart was the
release-blocking item for Step 15. See
[architecture section 20](ARCHITECTURE.md#execution-center-and-execution-settings-step-14).

Adaptive state integrity implemented on November 22, 2026, as Step 15A, the
first part of the release hardening: an adaptive record that is missing
after tracking began, an older copy, or one that disagrees with the task's
other saved records pauses the run before any agent call, and the API and
the Execution tab say the same; nothing is rebuilt. See
[architecture section 20](ARCHITECTURE.md#adaptive-state-integrity-step-15a).

Execution record integrity implemented on November 22, 2026, as Step
15B.1: a task whose execution record is missing while its history or runs
show recorded agent calls pauses before any agent call, and is never run
as a task never recorded nor given a new record with fresh budgets; the
API and the Execution tab say the same. See
[architecture section 20](ARCHITECTURE.md#execution-record-integrity-step-15b1).

The dashboard's Stop on native Windows implemented on November 25, 2026, as
Step 15B.2: a request that the verified run the page names carries out
itself, terminating only the job objects it holds and starting nothing
afterwards; refused for runs it cannot stop safely. See
[architecture section 20](ARCHITECTURE.md#stopping-a-run-from-the-dashboard-on-native-windows-step-15b2).

Task-lock recovery and platform hardening implemented on November 25, 2026,
as Step 15B.3: `--unlock` removes a lock left behind on native Windows too,
only once the run that took it and every process it recorded are shown gone
(never from a process number alone, never an unreadable lock, one `--unlock`
at a time); a supervised call's job object has a name the check can ask; a
run that is ending is shown as such; the dashboard receives no process
number. See
[architecture section 20](ARCHITECTURE.md#task-lock-recovery-and-the-status-of-an-ending-run-step-15b3).

## Separate proposal — 0.35 Evidence Engine

The request called its verification runner "Phase 2, step 1". That numbering
belongs to this separate proposal; using it for the next 0.3 phase would
conflict with Progress & Stagnation Detection. The two plans are kept apart
pending an explicit decision about their relationship.

Implemented in `753d957`: the existing evidence ledger and test stage support
typed configured checks, JUnit XML reports, observed results, masked logs,
snapshots and process cleanup, under the existing test consent. See
[architecture section 16](ARCHITECTURE.md#16-verification-runner) and
[its validation record](REVIEW.md#checks-patchrondo-runs-itself-october-17-2026).

Implemented on November 4, 2026 (the request's "Phase 2, step 2"): the
validity of each record (`VALID`, `STALE`, `INVALID`, `UNKNOWN`) apart from its
result; records that name the configuration of their check; ignored inputs a
check declares; checks bound to their environment; invalidation records with
a cause and the checks to run again; a hardened fingerprint. See
[architecture section 17](ARCHITECTURE.md#17-provenance-and-invalidation).

Implemented on November 4, 2026 (the request's "Phase 2, step 3"): the
acceptance gate, a deterministic decision (`PASS`, `FAIL`, `PENDING`,
`BLOCKED`, `NEEDS_REVERIFICATION`, `ERROR`) with a next action, evaluated at
every judgement and required by the one function that completes a task, on
the files and ledger it decided on; evidence references in the review answer,
checked and never proof; completion refused while a switch turns off what
the configured checks rely on. See
[architecture section 18](ARCHITECTURE.md#18-acceptance-gate). Gate profiles
(fast, standard, strict) are not implemented; the one policy is `standard`.

Implemented on November 5, 2026 (the request's "Phase 2, step 4", which
places the Verification Center and the evidence bundle in this proposal): a
Verification tab on the task page that shows the saved gate, the criteria and
the validity of every record with the actions the backend carries out, and
decides nothing; an exporter of summary and detailed evidence bundles with a
manifest of SHA-256 hashes, and `patchrondo bundle verify`, which checks one
without extracting it. Hashes are integrity, not authenticity: bundles are not
signed. See [architecture section 19](ARCHITECTURE.md#19-verification-center-and-evidence-bundles).

Still proposed: invalidation based on the files a check actually depends on
(test impact analysis), signed attestations (of bundles too), gate profiles
and the other later steps. Invalidation compares states: any change to a file Git
does not ignore makes every check result stale. The reserved `stale` result
stays unused: validity is not a result. No independent executor or new
authorization is granted by this roadmap.

## Research and other proposals — not approved release commitments

- Optional embedding-based reranking and decision-log indexing if lexical
  retrieval proves insufficient.
- Dedicated OS sandbox for tests (Docker/VM with minimal privileges).
- Real-provider validation per platform and CLI version, including resumption
  after interruption and observed quota/reset formats; named time zones and
  a possible supervisor service. A saved retry plan still needs a live run.
- Stale lock recovery on native Windows for agent calls of tasks without an
  execution record: their process files name a PID only, so `--unlock` keeps
  the lock (Step 15B.3 recovers it when every recorded process is shown gone;
  agent process trees of recorded tasks are supervised since Phase 2.5 Step
  09, and the dashboard's Stop uses them since Step 15B.2). Such calls are
  still terminated alone.
- Risky-tool approval requests and notifications; an independently consented
  executor for builds, packaging and integration checks beyond configured checks.
- Changing criterion kinds after task creation; continuing provider CLI
  sessions across steps, which currently start a fresh call each time.
- Word-by-word Claude output with thinking deltas filtered; a diff per
  iteration; additional Rondo illustrations ([design](DESIGN.md)).
- Browser validation on Linux/macOS and in Firefox/Safari.
