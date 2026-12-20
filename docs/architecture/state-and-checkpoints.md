[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 4. Resume, idempotency and limitations

A phase is complete only when `state.json` records the next `phase`. After an
abrupt termination, unfinished actions may be **repeated**: the model sees the
worktree with partial changes. Exactly-once execution is not guaranteed within a
phase, so work should be idempotent with respect to file contents. Events of
the history recorded since the last saved checkpoint are lost with it and are
not written afterwards (section 15).

If the runner dies with `SIGKILL`, child processes may continue working. `TaskLock`
and `*.active-process.json` (in `runs/iteration-NNN/`, in its
`test-draft-KK/` folders and in its attempt folders
`<phase>/attempt-NNN/`; `runfiles.process_files` takes any process file at
those depths, whatever its folders are called) prevent forced unlocking
while recorded PIDs are active. This does not replace OS supervision or prevent malicious processes from
creating additional children.

Configurable parameters include the maximum number of iterations, agent and test
timeouts, Claude turns, `allow_no_changes`, explicit trust in the configured tests
and the `recovery` limits described in section 8.

A task paused at `validate` with `awaiting_validation` or
`awaiting_authorization` is resumed like the pause for a missing test consent:
while nothing was attached, decided or changed, a run returns the saved state
with no event, no environment check and no provider call.

A task may carry `overrides` in its `state.json`, written once when it is
created: `workflow.max_iterations`, `workflow.agent_timeout_seconds`,
`workflow.test_timeout_seconds` and `recovery.enabled`, nothing else.
`core.validate_overrides` applies the configuration's own ranges, and
`core.effective_config` merges them over the project configuration in
`run_task` and in the recovery supervisor. A state without `overrides` (every
state written by 0.1) uses the project configuration unchanged. Tests, consent,
retry limits and `quota_only` cannot be overridden per task.

---

[Next · 5. Permissions and threat model](permissions.md)
