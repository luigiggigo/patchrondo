[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Execution Center

The **Execution** tab of a task shows how its agent calls ran under
[Adaptive Execution](adaptive-execution.md#adaptive-execution-limits-and-recorded-calls): who is
working, whether the task is moving, how much of its budgets is left, why it
paused and what you can do. It shows; it decides nothing, and looking at it
never starts an agent or changes the task.

- **At the top**, Rondo and one sentence: which agent is working on which
  call, or why the task waits. Four figures: who works now, the policy the
  task is bound to (and what the project says now, if that differs), the
  latest progress signal, and whether the next agent call fits the budgets.
  An integrity problem comes first, in red: for example, when the history
  shows iterations that were assessed and the record of their count is
  missing, the count is *unknown, not zero*. Since November 22, 2026 a run
  refuses such a task too (below).
- **The pause**, when there is one: what it means, what PatchRondo
  established, what remains unknown, and whether a Resume would start an
  agent call. The message saved with it and its codes are under *Technical
  details*.
- **What you can do**: Resume (the usual confirmation, after the task is read
  again; it could use your plan quota), Stop (only where the backend can stop the
  run; where a stop was asked, whether it is on its way, done, refused or not
  confirmed, with its codes under *Technical details*), and for an
  agent call that may still be running, the commands to diagnose it and,
  after you checked that nothing of it is left, to release it, which you run
  in a terminal. Changing a task's budget or policy is not available: budgets
  are frozen with the task. When the task's record has an integrity problem,
  or a Resume would start no agent call, Resume is not the main button; when
  PatchRondo would pause again before any agent call, the tab does not offer
  it and says why.
- **Budgets**: each line of the current step and of the task in its own unit
  (agent calls, Claude turns, time), with what was charged and what is left.
  A call whose usage the CLI did not report is charged the most it was
  allowed, and its usage is shown as unknown. Codex has no Claude turns.
  Tokens are observed only.
- **Progress**: the iterations in a row verified without verified progress,
  against the number that pauses the task, and each iteration's signal:
  verified progress, work observed but not verified (changed files are not
  proof), no verified progress, a confirmed regression, or unavailable. A
  review that asks for changes is the workflow working, not a failed call.
- **Agent calls**: every call with its ID, role, provider, kind (first call
  of the step, new call after a pause, automatic continuation), how it
  ended, its duration, usage, charges and logs. Calls of earlier steps are
  known from the history only and say so. *Show earlier calls* loads the
  rest of a long task.

The view is read again when the task changes and every few seconds while a
run works; it is not a live stream. A task that was never recorded says so
and keeps its Overview as it was. A task of a project that enables Adaptive
Execution is recorded from its next agent step.

---

[Next · Agents: models and options](agents.md)
