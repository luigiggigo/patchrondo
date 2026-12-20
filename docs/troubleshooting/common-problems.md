# Troubleshooting

| Symptom | First check |
| --- | --- |
| The browser never opens | Run `patchrondo --port 0 --no-browser` and open the private URL in the same environment. Keep the terminal open. |
| The repository is missing | Run `patchrondo projects` and check the home, selected project and Git root. |
| A CLI appears ready but the task pauses | Read [provider diagnostics](providers.md). Discovery checks installation, while admission also checks isolation. |
| A task is stuck or a process may remain | Read [Windows and WSL2](windows.md) and the [pause table](../reference/pause-reasons.md). |
| The review was approved but the task is open | Look for a missing requirement or stale record in [Verification](../user-guide/verification.md). |

When reporting a problem include the version, OS, checkpoint and sanitized reason. Omit session URLs, prompts and private logs. Follow [security reporting](../../SECURITY.md#reporting-a-vulnerability) for sensitive issues.
