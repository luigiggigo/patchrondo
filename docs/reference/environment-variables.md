# Runtime environment variables

Most users only need the home location. Keep defaults for protection switches. No switch authorizes an agent, expands test consent or verifies isolation.

| Variable | Default or trigger | Scope |
| --- | --- | --- |
| `PATCHRONDO_HOME` | `$HOME/.patchrondo` | Private state directory. CLI `--home` takes precedence. |
| `PATCHRONDO_DEV_ASSETS` | 1 opts in | Reload dashboard files while editing |
| `PATCHRONDO_NATIVE_PICKER` | 0 disables | Use the in-page folder chooser |
| `PATCHRONDO_DASHBOARD_STOP` | 0 disables | Native Windows stop requests |
| `PATCHRONDO_LIVE_ACTIVITY` | 0 selects legacy output | Streaming activity |
| `PATCHRONDO_PREFLIGHT` | 0 requests legacy behavior for simulations | Diagnostic compatibility only. The adapter independently refuses live calls. |
| `PATCHRONDO_VERIFICATION` | 0 selects legacy tests | Typed checks can then block completion |
| `PATCHRONDO_PROVENANCE` | 0 selects legacy invalidation | Declared inputs or environment constraints can then block completion |
| `PATCHRONDO_SUPERVISION` | 0 selects legacy supervision | Changes process containment. Leave enabled. |
| `PATCHRONDO_UI_CHILD` | Internal | Dashboard child process signal handling |
| `PATCHRONDO_WORKSPACE` | Internal | Agent settings location for dashboard runs |

See [testing](../TESTING.md) for test-only switches and [state layout](../user-guide/state.md) for sensitive files.
