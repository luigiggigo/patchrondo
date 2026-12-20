# Project configuration

Edit a project's `config.json` through Settings or back it up before a manual change. Keep the state directory outside the repository. This example matches new project defaults with a sample absolute path. Replace it with your repository path.

```json
{
  "version": 1,
  "repository": "/example/shop",
  "workflow": {
    "max_iterations": 6,
    "agent_timeout_seconds": 900,
    "test_timeout_seconds": 180,
    "claude_max_turns": 12,
    "allow_no_changes": false
  },
  "tests": {"enabled": false, "trust_acknowledged": false, "commands": []},
  "rag": {"enabled": true, "max_chunks": 8, "max_chars": 12000},
  "recovery": {
    "enabled": false,
    "quota_only": true,
    "max_consecutive_retries": 3,
    "initial_backoff_seconds": 120,
    "max_backoff_seconds": 1800,
    "max_total_wait_seconds": 86400,
    "reset_safety_margin_seconds": 30
  }
}
```

## Required settings and retrieval

| Field | Type and allowed values | Effect |
| --- | --- | --- |
| version | Integer 1 | Schema version. Preserve newer files unchanged. |
| repository | Absolute path string | Git root used to create task worktrees |
| workflow.max_iterations | Integer 1–50 | Caps loop iterations |
| workflow.agent_timeout_seconds | Integer 1–86400 | Agent time ceiling in seconds |
| workflow.test_timeout_seconds | Integer 1–86400 | Default time ceiling per check |
| workflow.claude_max_turns | Integer 1–86400 | Default Claude turn cap |
| workflow.allow_no_changes | Boolean | Allows review of an unchanged worktree |
| tests.enabled, tests.trust_acknowledged | Two booleans | Both must be true for project checks. Enabling without trust is refused. |
| tests.commands | List of nonempty string arrays | Ordered host commands. Inspect every argument. Enabled tests need commands or typed checks. |
| rag.enabled | Boolean | New projects enable local retrieval. Older configurations missing this section keep it off. |
| rag.max_chunks | Integer 1–50 | Maximum selected excerpts |
| rag.max_chars | Integer 1000–100000 | Bounds retrieved context. Inspect repository contents before sharing. |

## Quota recovery

| Field under recovery | Values | Effect |
| --- | --- | --- |
| enabled | Boolean | Opt in to attended retries |
| quota_only | true | Restricts retries to quota failures |
| max_consecutive_retries | Integer 1–10 | Caps successive retries |
| initial_backoff_seconds | Integer 10–3600 | First fallback delay |
| max_backoff_seconds | Integer 10–86400 | Maximum fallback delay, at least the initial delay |
| max_total_wait_seconds | Integer 60–604800 | Limits cumulative waiting |
| reset_safety_margin_seconds | Integer 0–3600 | Adds time after an explicit reset |

See [retry timing](../user-guide/recovery.md). A saved plan alone cannot start a process.

## Optional blocks

| Block | Omitted behavior | Reference |
| --- | --- | --- |
| agents | Default developer Claude, reviewer Codex. Each role accepts `claude` or `codex`. | [Role and model settings](../user-guide/agents.md) |
| verification | Only legacy commands | [Typed checks, report formats and artifacts](cli.md#checks-with-a-report) |
| execution | New unbound tasks use the legacy path | [Flags, profiles, ranges and limits](../user-guide/adaptive-execution.md) |

Task overrides cover the iteration cap, agent and test timeouts and recovery enablement. Agent settings are layered separately. Changing a project profile cannot replenish a bound task's budget. See [current provider restrictions](../STATUS.md).
