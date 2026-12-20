# Architecture and handoff contract

[Documentation](README.md) · [Operational status](STATUS.md)

Follow a task from [orchestration](architecture/orchestration.md) through [verification](architecture/verification.md) to the [gate](architecture/acceptance-gate.md). For a crash, start with [process supervision](architecture/process-supervision.md).

```mermaid
flowchart LR
    A[Task] --> B{Environment ready?}
    B -->|No| P[Pause]
    B -->|Yes| D[Develop]
    D --> T[Authorized checks]
    T --> R[Review]
    R -->|Changes| D
    R -->|Approved| G{Gate}
    G -->|Missing evidence| P
    G -->|Pass and recheck| C[Done]
    T --> L[(Evidence ledger)]
    L --> G
```

This diagram shows the main path. The current isolation check blocks live provider steps. A consent or verification error can pause before review.

## Core workflow

- [Record boundaries and module map](architecture/overview.md)
- [Invariants and review contract](architecture/orchestration.md)
- [4. Resume, idempotency and limitations](architecture/state-and-checkpoints.md)
- [Permissions, threat model and retrieval](architecture/permissions.md)

## Interface and providers

- [7. Interface and demo lifecycle](architecture/dashboard.md)
- [8. Quota recovery](architecture/quota-recovery.md)
- [Homes, settings and live process state](architecture/projects.md)
- [11. Live activity](architecture/activity.md)
- [12. Environment check, reviewer preflight and repair](architecture/environment.md)
- [13. Agent settings](architecture/providers.md)
## Evidence and completion

- [14. Acceptance criteria, capabilities and evidence](architecture/evidence-engine.md)
- [15. Workflow history](architecture/history.md)
- [16. Verification runner](architecture/verification.md)
- [17. Provenance and invalidation](architecture/provenance.md)
- [18. Acceptance gate](architecture/acceptance-gate.md)
- [19. Verification Center and evidence bundles](architecture/bundles.md)
## Adaptive execution and recovery

- [20. Adaptive Execution: records and limits](architecture/execution.md)
- [Outcomes, budgets and releases (Step 05)](architecture/budgets.md)
- [Continuation briefs (Step 06)](architecture/continuation.md)
- [Crash reconciliation and process supervision (Step 09)](architecture/process-supervision.md)
- [Native session resume (Step 10)](architecture/native-session.md)
- [Progress signals (Step 11)](architecture/progress.md)
- [Execution report and dashboard API (Step 13)](architecture/reporting.md)
- [Adaptive state integrity (Step 15A)](architecture/integrity.md)
- [Stopping a run from the dashboard on native Windows (Step 15B.2)](architecture/stop-and-locks.md)

## Section links

These links preserve earlier bookmarks. Choose the chapter above to read it in full.

<a id="03-record-boundaries"></a>

- [0.3 record boundaries](architecture/overview.md#03-record-boundaries)

<a id="1-components"></a>

- [1. Components](architecture/overview.md#1-components)

<a id="2-invariants"></a>

- [2. Invariants](architecture/orchestration.md#2-invariants)

<a id="3-review-contract"></a>

- [3. Review contract](architecture/orchestration.md#3-review-contract)

<a id="4-resume-idempotency-and-limitations"></a>

- [4. Resume, idempotency and limitations](architecture/state-and-checkpoints.md#4-resume-idempotency-and-limitations)

<a id="5-permissions-and-threat-model"></a>

- [5. Permissions and threat model](architecture/permissions.md#5-permissions-and-threat-model)

<a id="6-retrieval-layer"></a>

- [6. Retrieval layer](architecture/permissions.md#6-retrieval-layer)

<a id="7-interface-and-demo-lifecycle"></a>

- [7. Interface and demo lifecycle](architecture/dashboard.md#7-interface-and-demo-lifecycle)

<a id="8-quota-recovery"></a>

- [8. Quota recovery](architecture/quota-recovery.md#8-quota-recovery)

<a id="9-home-projects-and-settings"></a>

- [9. Home, projects and settings](architecture/projects.md#9-home-projects-and-settings)

<a id="10-process-truth-and-live-updates"></a>

- [10. Process truth and live updates](architecture/projects.md#10-process-truth-and-live-updates)

<a id="11-live-activity"></a>

- [11. Live activity](architecture/activity.md#11-live-activity)

<a id="12-environment-check-reviewer-preflight-and-repair"></a>

- [12. Environment check, reviewer preflight and repair](architecture/environment.md#12-environment-check-reviewer-preflight-and-repair)

<a id="13-agent-settings"></a>

- [13. Agent settings](architecture/providers.md#13-agent-settings)

<a id="data"></a>

- [Data](architecture/providers.md#data)

<a id="the-table-of-settings"></a>

- [The table of settings](architecture/providers.md#the-table-of-settings)

<a id="custom-arguments-and-configuration-overrides"></a>

- [Custom arguments and configuration overrides](architecture/providers.md#custom-arguments-and-configuration-overrides)

<a id="what-the-clis-offer"></a>

- [What the CLIs offer](architecture/providers.md#what-the-clis-offer)

<a id="freezing"></a>

- [Freezing](architecture/providers.md#freezing)

<a id="failures"></a>

- [Failures](architecture/providers.md#failures)

<a id="test-configuration-and-the-test-call"></a>

- [Test configuration and the test call](architecture/providers.md#test-configuration-and-the-test-call)

<a id="limits"></a>

- [Limits](architecture/providers.md#limits)

<a id="14-acceptance-criteria-capabilities-and-evidence"></a>

- [14. Acceptance criteria, capabilities and evidence](architecture/evidence-engine.md#14-acceptance-criteria-capabilities-and-evidence)

<a id="data-1"></a>

- [Data](architecture/evidence-engine.md#data)

<a id="classification"></a>

- [Classification](architecture/evidence-engine.md#classification)

<a id="capabilities"></a>

- [Capabilities](architecture/evidence-engine.md#capabilities)

<a id="planning"></a>

- [Planning](architecture/evidence-engine.md#planning)

<a id="evidence"></a>

- [Evidence](architecture/evidence-engine.md#evidence)

<a id="verification"></a>

- [Verification](architecture/evidence-engine.md#verification)

<a id="the-review-settled"></a>

- [The review, settled](architecture/evidence-engine.md#the-review-settled)

<a id="findings-of-the-reviews"></a>

- [Findings of the reviews](architecture/evidence-engine.md#findings-of-the-reviews)

<a id="in-the-loop"></a>

- [In the loop](architecture/evidence-engine.md#in-the-loop)

<a id="what-a-person-does"></a>

- [What a person does](architecture/evidence-engine.md#what-a-person-does)

<a id="shown-as-the-ledger-has-them"></a>

- [Shown as the ledger has them](architecture/evidence-engine.md#shown-as-the-ledger-has-them)

<a id="older-tasks"></a>

- [Older tasks](architecture/evidence-engine.md#older-tasks)

<a id="limits-1"></a>

- [Limits](architecture/evidence-engine.md#limits)

<a id="15-workflow-history"></a>

- [15. Workflow history](architecture/history.md#15-workflow-history)

<a id="references"></a>

- [References](architecture/history.md#references)

<a id="ids-checkpoints-and-resume"></a>

- [IDs, checkpoints and Resume](architecture/history.md#ids-checkpoints-and-resume)

<a id="older-histories"></a>

- [Older histories](architecture/history.md#older-histories)

<a id="the-four-records-read-together"></a>

- [The four records read together](architecture/history.md#the-four-records-read-together)

<a id="limits-2"></a>

- [Limits](architecture/history.md#limits)

<a id="16-verification-runner"></a>

- [16. Verification runner](architecture/verification.md#16-verification-runner)

<a id="data-2"></a>

- [Data](architecture/verification.md#data)

<a id="running"></a>

- [Running](architecture/verification.md#running)

<a id="the-record"></a>

- [The record](architecture/verification.md#the-record)

<a id="in-the-loop-1"></a>

- [In the loop](architecture/verification.md#in-the-loop)

<a id="limits-3"></a>

- [Limits](architecture/verification.md#limits)

<a id="17-provenance-and-invalidation"></a>

- [17. Provenance and invalidation](architecture/provenance.md#17-provenance-and-invalidation)

<a id="validity"></a>

- [Validity](architecture/provenance.md#validity)

<a id="workspace-fingerprint"></a>

- [Workspace fingerprint](architecture/provenance.md#workspace-fingerprint)

<a id="provenance-of-a-record"></a>

- [Provenance of a record](architecture/provenance.md#provenance-of-a-record)

<a id="invalidation"></a>

- [Invalidation](architecture/provenance.md#invalidation)

<a id="who-is-told"></a>

- [Who is told](architecture/provenance.md#who-is-told)

<a id="limits-4"></a>

- [Limits](architecture/provenance.md#limits)

<a id="18-acceptance-gate"></a>

- [18. Acceptance gate](architecture/acceptance-gate.md#18-acceptance-gate)

<a id="paths-to-done-before-the-gate"></a>

- [Paths to `done` before the gate](architecture/acceptance-gate.md#paths-to-done-before-the-gate)

<a id="the-decision"></a>

- [The decision](architecture/acceptance-gate.md#the-decision)

<a id="findings"></a>

- [Findings](architecture/acceptance-gate.md#findings)

<a id="in-the-loop-2"></a>

- [In the loop](architecture/acceptance-gate.md#in-the-loop)

<a id="the-reviewer"></a>

- [The reviewer](architecture/acceptance-gate.md#the-reviewer)

<a id="auditing"></a>

- [Auditing](architecture/acceptance-gate.md#auditing)

<a id="older-tasks-1"></a>

- [Older tasks](architecture/acceptance-gate.md#older-tasks)

<a id="trust-boundaries-and-limits"></a>

- [Trust boundaries and limits](architecture/acceptance-gate.md#trust-boundaries-and-limits)

<a id="19-verification-center-and-evidence-bundles"></a>

- [19. Verification Center and evidence bundles](architecture/bundles.md#19-verification-center-and-evidence-bundles)

<a id="read-model"></a>

- [Read model](architecture/bundles.md#read-model)

<a id="the-bundle"></a>

- [The bundle](architecture/bundles.md#the-bundle)

<a id="checking-a-bundle"></a>

- [Checking a bundle](architecture/bundles.md#checking-a-bundle)

<a id="limits-5"></a>

- [Limits](architecture/bundles.md#limits)

<a id="20-adaptive-execution-records-and-limits"></a>

- [20. Adaptive Execution: records and limits](architecture/execution.md#20-adaptive-execution-records-and-limits)

<a id="attempt-folders-step-03"></a>

- [Attempt folders (Step 03)](architecture/execution.md#attempt-folders-step-03)

<a id="attempt-lifecycle-step-04"></a>

- [Attempt lifecycle (Step 04)](architecture/execution.md#attempt-lifecycle-step-04)

<a id="outcomes-budgets-and-releases-step-05"></a>

- [Outcomes, budgets and releases (Step 05)](architecture/budgets.md#outcomes-budgets-and-releases-step-05)

<a id="budget-integrity-step-051"></a>

- [Budget integrity (Step 05.1)](architecture/budgets.md#budget-integrity-step-051)

<a id="continuation-briefs-step-06"></a>

- [Continuation briefs (Step 06)](architecture/continuation.md#continuation-briefs-step-06)

<a id="automatic-continuation-of-the-developer-step-07"></a>

- [Automatic continuation of the developer (Step 07)](architecture/continuation.md#automatic-continuation-of-the-developer-step-07)

<a id="automatic-continuation-of-the-reviewer-step-08"></a>

- [Automatic continuation of the reviewer (Step 08)](architecture/continuation.md#automatic-continuation-of-the-reviewer-step-08)

<a id="crash-reconciliation-and-process-supervision-step-09"></a>

- [Crash reconciliation and process supervision (Step 09)](architecture/process-supervision.md#crash-reconciliation-and-process-supervision-step-09)

<a id="native-session-resume-step-10"></a>

- [Native session resume (Step 10)](architecture/native-session.md#native-session-resume-step-10)

<a id="progress-signals-step-11"></a>

- [Progress signals (Step 11)](architecture/progress.md#progress-signals-step-11)

<a id="adaptive-decision-policy-step-12"></a>

- [Adaptive decision policy (Step 12)](architecture/progress.md#adaptive-decision-policy-step-12)

<a id="execution-report-and-dashboard-api-step-13"></a>

- [Execution report and dashboard API (Step 13)](architecture/reporting.md#execution-report-and-dashboard-api-step-13)

<a id="execution-center-and-execution-settings-step-14"></a>

- [Execution Center and execution settings (Step 14)](architecture/reporting.md#execution-center-and-execution-settings-step-14)

<a id="adaptive-state-integrity-step-15a"></a>

- [Adaptive state integrity (Step 15A)](architecture/integrity.md#adaptive-state-integrity-step-15a)

<a id="execution-record-integrity-step-15b1"></a>

- [Execution record integrity (Step 15B.1)](architecture/integrity.md#execution-record-integrity-step-15b1)

<a id="stopping-a-run-from-the-dashboard-on-native-windows-step-15b2"></a>

- [Stopping a run from the dashboard on native Windows (Step 15B.2)](architecture/stop-and-locks.md#stopping-a-run-from-the-dashboard-on-native-windows-step-15b2)

<a id="task-lock-recovery-and-the-status-of-an-ending-run-step-15b3"></a>

- [Task-lock recovery and the status of an ending run (Step 15B.3)](architecture/stop-and-locks.md#task-lock-recovery-and-the-status-of-an-ending-run-step-15b3)
