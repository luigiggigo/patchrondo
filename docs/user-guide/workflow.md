[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Loop behavior

```text
new -> [Git worktree + task.md + state.json]
           |
           v
       environment check (no model): agents, Git, review sandbox
           | repairs what it may, checks again; otherwise -> PAUSED
           v
       developer CLI
           | handoff.md
           v
       test runner (local; opt-in)
           | results in state.json + log files
           v
       environment check again (reused while nothing it depends on changed)
           v
       reviewer CLI (read-only)
           | structured review JSON: a verdict about the code, one outcome per criterion
           +-- APPROVED + passing tests + changes = code approved
           |       +-- every required criterion verified by evidence -> DONE
           |       +-- otherwise -> PAUSED at validate (no agent is called there)
           |               evidence attached, operation authorized -> resume -> DONE
           |               a check of yours failed -> feedback.md -> developer (next iteration)
           +-- a change to the code is asked / failing tests -> feedback.md -> developer (next iteration)
           +-- BLOCKED / too many iterations -> BLOCKED
           +-- quota / timeout / invalid output / Ctrl+C -> PAUSED -> resume
               (quota only, opt-in: wait for the reset or a backoff, then retry)
```

AI review is one input: the orchestrator independently checks test results,
whether changes exist and the evidence of every required criterion. Review
comments are feedback, not permission to bypass checks. A request for changes
that names no change to the code does not start another development step. State files are saved atomically after every phase. Following an abrupt
interruption, `resume` **repeats only the unfinished phase**, although partially
completed agent actions may require an additional check.

Before and after review, a fingerprint of tracked/untracked files (excluding
ignored files), the configured test commands and checks, and the inputs and
environment a check declares are checked. If they differ from the last test
checkpoint, the task pauses with `stale_tests`; `resume` starts at the test
phase. This check does not cover external dependencies, ignored files a check
does not declare or submodules that were never initialized. Do not modify
these during a task. A file that cannot be read, or that keeps changing while
it is read, pauses the task with `fingerprint_unavailable`: nothing is taken
as verified on files PatchRondo could not read.

---

[Next · Adaptive Execution: limits and recorded calls](adaptive-execution.md)
