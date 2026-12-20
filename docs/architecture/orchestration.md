[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 2. Invariants

- The code of a task is approved **if and only if** review is approved, all tests pass and changes exist (or `allow_no_changes=true`).
- A task reaches `done` only after the [gate and final recheck](acceptance-gate.md) confirm that its code is approved and every required acceptance criterion is verified by records of the evidence ledger that still count ([section 14](evidence-engine.md#14-acceptance-criteria-capabilities-and-evidence)). Approved code with a required criterion open pauses the task at the `validate` checkpoint; it is never completed and never sent back to a developer who cannot change the outcome.
- A criterion is verified only by evidence: a command PatchRondo ran, a review the backend settled, a check the user attached. The developer's handoff is never evidence, and the reviewer's word counts only for criteria the plan gives it to verify.
- File fingerprints and configured test commands must match the test checkpoint before and after review, and so must the inputs a check declares and its environment when it asks for it. Changes during a pause require fresh tests. Ignored files a check does not declare, external services and submodules that were never initialized are not fingerprinted (section 17).
- Only evidence that is `VALID` counts: intact, of a shape this version writes, and about the task as it is now. A result that was observed is never rewritten; what stops counting is named by an `invalidation` record with its cause (section 17).
- The developer cannot award itself an `APPROVED` verdict.
- Claude reviewer uses read-only file tools; Codex reviewer uses the `read-only` sandbox and can execute commands allowed by it. Change requests are passed to the developer as data.
- State moves between atomically saved checkpoints: `develop` -> `test` -> `review` -> `complete`, or `develop` in the next iteration. `review` -> `validate` -> `complete` is the path of a task whose code is approved while criteria are open; `validate` goes back to `test` when evidence that only the project's commands and a review can give is missing, and to `develop` when a check by the user failed. No agent is called at `validate`.
- If an agent subprocess fails, the loop stops in `PAUSED`. A failed test proceeds to review so the reviewer can provide useful feedback; a check that gave no result (a timeout, an error, or blocked before it started) pauses at the test phase, since it says nothing about the code (section 16).
- A result of a check is what PatchRondo observed and put in the ledger before telling anybody: never what an agent said, never a report the run did not write, never a run that changed the task's files (section 16).
- Tests that are not enabled are a missing prerequisite, not work for the reviewer: the loop pauses at the `test` checkpoint with `tests_disabled` before any reviewer call, also from a saved `review` checkpoint whose tests were disabled afterwards (the saved results are replaced by a skipped entry). A run started while that pause and the missing consent both still hold returns the saved state unchanged: no event, no environment check, no provider call. With tests enabled, Resume runs them and then the review.
- Only a `quota` pause can be retried without a person, only when recovery is active, and never before its persisted `resume_at`. No task lock is held while waiting, and no lock is ever removed automatically (section 8).
- The orchestrator does not automatically merge, push, commit or install dependencies.
- The task branch is separate from main. The external test runner executes project commands on the host and requires explicit consent.
- What the interface says about a process comes from a check of that process, never from `status` alone, and a failed check is reported as unknown (section 10).
- Live activity is an observation. The engine never reads the journal, what an agent says while it works is never its answer, and failing to observe or to record never fails a step (section 11).
- The findings of the reviews are a record. They decide nothing, an ID is never given to a second problem, a link is checked and never guessed, and a finding a review leaves out is not resolved (section 14, "Findings of the reviews").
- The history of a task records what the orchestration did. Its events are written by the backend, numbered once, saved with the checkpoints and never rewritten; they prove nothing, and the engine never reads them to decide (section 15).
- A project is trusted for tests only by explicit consent given for that project; registering or importing one never enables tests.

# 3. Review contract

The reviewer returns only an object:

```json
{
  "verdict": "CHANGES_REQUESTED",
  "summary": "JWT expiration is not checked correctly",
  "issues": [
    {
      "severity": "high",
      "path": "src/auth.py",
      "description": "Check exp against UTC and add expired-token tests",
      "kind": "CODE_CHANGES_REQUIRED",
      "finding_id": "RF-001",
      "criterion_id": "AC-01"
    }
  ],
  "criteria": [
    {"id": "AC-01", "outcome": "CODE_CHANGES_REQUIRED", "note": "Expired tokens are accepted"},
    {"id": "AC-03", "outcome": "MANUAL_ACTION_REQUIRED", "note": "Needs a browser"}
  ]
}
```

Allowed verdicts are `APPROVED`, `CHANGES_REQUESTED` and `BLOCKED`. The
verdict is about the **code**. An approval that names a change the code
requires is automatically downgraded (`acceptance.requires_change`): an issue
of kind `CODE_CHANGES_REQUIRED`, whatever its severity, or an issue without a
kind whose severity is `high` or `critical`. `reported_verdict` keeps the
answer and `normalized` is `code_change_named`. The orchestrator always
applies its own test gate, independently of the model's opinion.

`issues[].kind` says what an issue is about: `CODE_CHANGES_REQUIRED` (a
change the code requires; the default, and the only kind that goes back to
the developer), `OBSERVATION` (a remark about the code that asks for no
change: it never blocks an approval and is sent to nobody),
`VALIDATION_REQUIRED`, `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED` or
`MANUAL_ACTION_REQUIRED`. `criteria` gives each acceptance criterion one
outcome: `SATISFIED`, `CODE_CHANGES_REQUIRED`, one of the four that hand a
criterion over, or `NOT_ASSESSED`. The schema passed to the CLIs
(`acceptance.REVIEW_SCHEMA`) requires both. `parse_review` also accepts an
answer without them, but for a task whose criteria were given when it was
created such an answer cannot approve the code: an approval needs an outcome
for each criterion the reviewer verifies. Only a task read back from its
`task.md` takes an approval without outcomes as a review of the code as a
whole, as before criteria were tracked. The backend validates the answer and
settles it against the plan of the task; section 14 has the rules.

`issues[].finding_id` names a problem an earlier review reported, by the ID
PatchRondo gave it, and `issues[].criterion_id` the criterion an issue is
about; each is empty when there is none. They are links the backend checks
before it keeps them: a value it cannot use links nothing and never makes an
answer invalid, and an answer without them is read as before (section 14,
"Findings of the reviews").

The developer produces a Markdown handoff with *Changes*, *Decisions*, *Remaining
concerns* and *Suggested tests*. `task.md`, `handoff.md`, `feedback.md` and test
results are supplied through prompts and files; complete historical conversations
are not concatenated. Each iteration keeps prompts, logs and replies for auditing.

---

[Next · 4. Resume, idempotency and limitations](state-and-checkpoints.md)
