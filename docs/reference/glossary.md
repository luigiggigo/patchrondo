# Glossary

| Term | Meaning |
| --- | --- |
| Task contract | The criteria, verification plan and approval state for one task. |
| Worktree | A separate checkout sharing the repository's Git data and host permissions. |
| Evidence ledger | Append-only records of observed checks, reviews, decisions and invalidations. |
| Provenance | Which files, inputs and settings an observation covers. |
| Acceptance gate | The decision that checks approval and required evidence before completion. |
| Finding (RF) | An identified review issue. Its disappearance does not prove a fix. |
| Workflow event (WE) | A checkpointed description of what orchestration did. |
| Iteration | One pass through development and the applicable checks and review. |
| Attempt (CX) | One recorded provider invocation within a step. |
| Frozen policy | The limits a task retains across retries and project edits. |
| Continuation | An eligible follow-up call within a step and its remaining budget. |
| Progress window | The observations compared at the boundaries of one iteration. |
| Reconciliation | Checking an uncertain attempt against launch and process records before further work. |
| Resume | Continue from the saved checkpoint after rechecking prerequisites. |

See the [records diagram](../architecture/overview.md) and [pause reasons](pause-reasons.md).
