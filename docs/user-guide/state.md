[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# State layout

```text
~/.patchrondo/                  # the home (--home or PATCHRONDO_HOME)
  settings.json                 # global preferences: default roles, theme, selected project
  agents.json                   # global agent settings, your presets, models you added or tested
  projects.json                 # project registry: ID, display name, state directory
  projects/
    P-1a2b3c4d/                 # state directory of one project
      config.json               # repository, workflow, tests, rag, recovery, optional agents and agent_settings
      empty-hooks/
      index/
        rag.sqlite3             # local retrieval index (rebuildable; safe to delete)
        last-index.json         # result of the last index update requested in the interface
      tasks/
        T-.../
          task.md
          state.json            # also the last environment check ("environment"), the task's own agent
                                # settings ("agent_settings"), what each step was started with ("agent_runs")
                                # and the criteria with their plan, status and results ("acceptance");
                                # with Adaptive Execution on, the calls of the current step ("execution")
          evidence.jsonl        # evidence ledger: append-only, each record chained to the one before
          handoff.md
          feedback.md
          report.md
          ui-run.log            # output of runs started from the interface
          activity.jsonl        # live activity: one event per line, appended by every run
          attached/<pid>.json   # present while a run or resume process is alive
          runs/
            iteration-001/
              developer.prompt.md
              developer.command.txt      # the command of a step that had agent settings, credentials masked
              developer.stdout.log
              developer.stderr.log       # ends with a [PatchRondo] line when stopping the CLI was not confirmed
              developer.reply.md
              reviewer.prompt.md
              reviewer.last-message.txt  # Codex
              review.schema.json         # Codex
              reviewer.reply.md
              3f9c2a1b-test-01.log       # output of check 1 of run 001-3f9c2a1b, secrets masked
              3f9c2a1b-test-01.junit.xml # its report, when it reads one (test-01.log before the runner)
              develop/attempt-001/       # with Adaptive Execution on: the developer.* files of one call
              review/attempt-001/        # with Adaptive Execution on: the reviewer.* files of one call
      worktrees/                # the one folder made readable for a review sandbox (Windows)
        T-.../                  # isolated Git worktree for each task
```

A home created by 0.1 has `config.json`, `tasks/`, `worktrees/` and `index/`
directly at its root. That layout is one project and stays where it is; the
registry then refers to it as `"home": "."`.

See [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md) for state transitions, the
registry and the retrieval layer.

Task memory consists of `task.md`, `state.json`, `handoff.md`, `feedback.md` and
previous runs. Retrieved context supplements it but never replaces it.

---

[Next · Local retrieval (RAG)](retrieval.md)
