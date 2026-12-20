# Windows and WSL2

Use Git and Python from the environment that owns the task. Check `git --version` and `python --version` there. Paths and credentials can differ between PowerShell and WSL2.

If a run appears stuck, open **Execution**. A run marked *exiting* has released its lock but still needs to finish. Wait for it. If the interface cannot confirm termination, preserve the task and inspect its [attempt diagnosis](../reference/pause-reasons.md#inspect-an-uncertain-call).

On native Windows a process number alone cannot prove identity. A refused access check leaves the result unknown. Never delete a lock or process file by hand. CLI `--unlock` can also continue a run. Use it only when you intend to resume and the [lock checks](../architecture/stop-and-locks.md) permit removal.

If the page says that Codex cannot change the project copy, the folders were probably created with Python 3.13, which names your user only as their owner. *Allow this copy and continue* changes the access list of that task's copy after you confirm it. Each task asks again.

For access errors inspect [preparation and repairs](../user-guide/preparation.md). Avoid global Git trust or elevated execution.
