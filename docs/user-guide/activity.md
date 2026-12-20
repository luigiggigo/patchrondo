[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Live Activity

PatchRondo asks both CLIs to print what they do while they work, and the
*Live Activity* tab of a task shows it, normally within a second:

- who is working (provider and role), the iteration, the time since the step
  started and the latest event;
- the messages the agent wrote, its tool calls and how they ended, the files
  it changed, each test command PatchRondo ran with its exit status, errors
  reported by the CLI, and the end of every attempt;
- *Follow* keeps the newest row in view and switches itself off when you
  scroll up; long messages and outputs open in place; a filter narrows the
  list; *Full logs* opens the saved transcripts.

What to know about it:

- **The journal supplies no verdict.** Only final results supply answers.
  The adapter separately rejects a call on an unauthorized capability event.
  What a reviewer writes while it works is progress: text that looks like a
  verdict is shown as withheld, and a task is never approved before
  PatchRondo has validated the final answer and the tests have passed.
- **Internal reasoning is left out.** Claude's thinking blocks and Codex's
  reasoning summaries are not shown, not written to the activity journal and
  not written to the transcript saved for the step.
- **It is recorded.** Events are appended to `activity.jsonl` in the task's
  private directory and never rewritten: a retry or a resume adds a new
  attempt after the earlier ones. Closing the page or the interface loses
  nothing; reopening shows what was recorded and continues from there without
  repeating an event. Text is bounded in length, and values that look like
  credentials are masked on a best-effort basis. Treat the journal like the
  logs: private project data.
- **How the CLIs are started.** Claude Code with
  `--output-format stream-json --verbose` instead of `--output-format json`,
  Codex with `codex exec --json`. Tools, permissions, sandbox and login are
  unchanged, and so are `--json-schema`, `--output-schema` and
  `--output-last-message`. The options were read from the help of Claude Code
  2.1.291 and 2.1.295 and of Codex CLI 0.160.1, and the Codex event format
  from its source at `rust-v0.160.1`. No authorized real run has confirmed
  them yet; the [real provider check](../TESTING.md#real-provider-check-uses-plan-quota)
  now tests exactly this.
- **When a CLI cannot stream.** If a CLI refuses these options before it
  starts, PatchRondo starts the step again with the previous options, and the
  view says that the step has no live activity. Nothing is shown that was not
  reported. Set `PATCHRONDO_LIVE_ACTIVITY=0` in the environment of
  `patchrondo` to use the previous options always.
- **Limits.** A CLI may buffer its own output, and Claude Code prints a
  message when it is complete, not word by word. One attempt records up to
  5000 events, with up to 4000 characters of a message; the end of the
  attempt says how many events were not recorded. The view was checked in
  Chrome on Windows with scripted CLIs only.

---

[Next · Choosing a folder](projects.md)
