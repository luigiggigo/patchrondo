# Pause reasons

Read the saved reason and the current **Execution** and **Verification** views first. These are common stops. A Resume may return unchanged when a prerequisite is still missing.

| Reason | What happened | Safe next step |
| --- | --- | --- |
| `capability_isolation_unverified` | External tool access is unknown | [Check provider status](../STATUS.md). Retrying or signing in again cannot validate it. |
| `unauthorized_capability` | The CLI started with, or used, a tool the role was not given | Keep the records private. Inspect possible side effects before further work. |
| `sandbox_write_denied` | A Codex developer cannot change the task's copy on Windows | Confirm **Allow this copy and continue** if it is offered. Otherwise read the cause in [preparation](../user-guide/preparation.md). |
| `developer_sandbox_unavailable` | The development sandbox did not run | Update Codex CLI, then resume. Do not switch the sandbox off. |
| `developer_sandbox_not_confined` | The development sandbox changed a file outside the copy | Stop using that configuration. Check the sandbox settings of Codex before resuming. |
| `tests_disabled` | Consent is missing | Review [commands and trust](cli.md#2-explicitly-authorize-tests) for this repository. Leave disabled if uncertain. |
| `verification_error` or `verification_blocked` | A check yielded no usable verdict | Inspect the command, executable, permissions and fresh report. Fix the cause before retrying. |
| `awaiting_validation` | A required criterion lacks proof | Open Verification, locate the criterion and attach the requested reference or file if appropriate. |
| `awaiting_authorization` | A decision is needed | Review the operation. A grant records permission only. |
| `completion_refused` | The gate or its evidence changed, or a protection is unavailable | Compare the files, ledger and check configuration. Restore required protections. Never edit the ledger. |
| `budget_exhausted` | The next call exceeds a frozen limit | Inspect the limiting unit. Plan a separate follow-up task if needed. |
| `attempt_uncertain` | Process termination is unclear | Use the read-only diagnosis below. Never release a possibly active attempt. |
| `attempt_reconciled` | The engine settled an interrupted call | Inspect its files and effects before deciding whether to resume. |
| `no_progress` or `regression` | The adaptive policy halted at an iteration boundary | Compare current checks with the previous window and review the diff before continuing. |
| `execution_record_missing` or `adaptive_inconsistent` | Saved records disagree | Preserve the complete task directory. Seek recovery assistance without resetting counters. |
| `quota` | Provider quota was exhausted | Check the [saved plan](../user-guide/recovery.md). Avoid starting a second supervisor. |

## Inspect an uncertain call

Substitute the task and attempt IDs shown on your screen. This form only reports the diagnosis.

```bash
patchrondo release-attempt T-a1b2c3d4e5f6 CX-0003
```

A lock and an attempt are separate. See [Windows process checks](../troubleshooting/windows.md).
