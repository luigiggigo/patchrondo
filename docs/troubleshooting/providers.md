# Provider diagnostics

1. Read [operational status](../STATUS.md). If the reason is `capability_isolation_unverified`, stop. No supported account setting resolves that check.
2. For installation problems only, `patchrondo doctor` checks installed CLI versions and authentication without sending a model prompt. Run it in the same environment as the dashboard.
3. For configuration errors, inspect the effective [agent settings](../user-guide/agents.md). Saved profiles, MCP options and custom arguments may be rejected during command construction even if older tasks contain them.
4. For historical quota stops, inspect the saved [retry plan](../user-guide/recovery.md). A waiting process and a saved plan are different things.

Keep provider logs private. The [validation record](../validation/provider-validation.md) explains the external capability issue.
