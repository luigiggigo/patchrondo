[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Agents: models and options

*Agents* is where you choose what each role runs with, without editing a JSON
or TOML file and without touching the CLIs' own configuration: PatchRondo
passes your choices as arguments of each call.

**Each role has its own settings.** The developer and the reviewer are
configured separately, and separately for Claude Code and for Codex, so the
same agent can play both roles with two models, and switching the agent of a
role keeps what you chose for each.

**Basic**, on the card:

- *Agent*: Claude or Codex (a project can also follow the global default; a
  task keeps the agents it was created with);
- *Preset*: *CLI default* (nothing is passed, as before), *Fast*, *Balanced*,
  *Max quality*, or *Custom* when your values match none. A preset fills in
  the model and the effort; it is a starting point, not a link, so changing a
  preset later never changes a task;
- *Model* and *Effort*, with the state of the CLI under them.

**Advanced** unfolds the rest by category, each setting with a line that says
what it does and the option it becomes:

| | Claude Code | Codex |
|---|---|---|
| Model | `--model` (alias or full name), `--effort`, `--fallback-model` | `--model`, reasoning effort as `-c model_reasoning_effort=…` |
| Execution and permissions | `--permission-mode` (`dontAsk`, `acceptEdits`, `plan`, `auto`) | `--sandbox`, `--ask-for-approval`, `--ignore-user-config` (always applied) |
| Limits | `--max-turns`, `--max-budget-usd`, step timeout | step timeout |
| Folders and tools | `--tools`, deny rules, `--add-dir`, `--strict-mcp-config` with MCP tools denied | web search (`-c web_search=…`, off unless you choose a mode), `--add-dir`; plugins, connectors, hooks and delegation always off |
| Prompt | `--append-system-prompt`, extra instructions | extra instructions |
| Session and streaming | keep or drop the CLI's session transcript, live activity | ephemeral session, live activity |
| Configuration | | `-c key=value` overrides |
| Custom arguments | developer only | developer only |

**Where the lists come from.** *Refresh* asks the installed CLIs, without any
model call, for their version, login and help, and Codex for its model
catalog (`codex debug models`, or the catalog shipped with the binary when
that does not answer) and its profile files. A setting whose option the
installed CLI does not list is shown disabled with that reason, except where
the CLI's documentation names it (`--max-turns` is not printed by `claude
--help`). Claude Code has no command that lists models: its list is the
aliases its documentation names. You can always type another model ID.

**Listed is not usable.** No list says what your account may use. A model
that nothing has confirmed is marked *Not verified for your account*, and
the optional *Test with a real call* currently returns `capability_isolation_unverified` even after confirmation. Refresh and *Test configuration* can still inspect settings without asking a model.

**Three levels.** A value is looked up in the task, then in the project, then
in the global preferences, then in PatchRondo's default. The nearest level
that sets it wins, and each value on the page shows where it comes from, with
a button to go back to the inherited one. *New task → Advanced* sets the
model and effort of one task; its other settings are on *Agents* once the
task exists (from *Agent settings* on its page).

**A step keeps the settings it started with.** The settings in effect are
frozen when a step (one role in one iteration) first starts and saved with
the task. A resume, a retry and an automatic recovery of that step repeat the
same call, whatever was edited meanwhile; an edit applies from the next step.
When a stopped step's settings differ from those of now, the task page says so
and offers *Use the current settings*: nothing is switched silently. The task
header, its details, the report and the start of every attempt in *Live
Activity* name the model and effort that were used; the *Logs* tab has the
command of each configured step, with credentials masked.

**Saved settings and execution.** Older records may retain custom arguments, MCP settings, Codex profiles and unreviewed overrides. Command construction refuses them even with acknowledgement. Claude also gets `--safe-mode`.

**What does not change.** The reviewer is read-only: a Codex reviewer always
runs in the `read-only` sandbox and a Claude reviewer with its three reading
tools, and neither can be given custom arguments, additional writable folders
or MCP servers. Claude Code always runs `--restricted`, which refuses
`bypassPermissions`. An option that widens what the developer can touch
(`danger-full-access`, a tool that runs commands, a folder outside the task's
copy, MCP servers, an unreviewed configuration key, any custom argument) is
saved only after you tick an acknowledgement that says what it allows, asked
again whenever the value changes. Options that remove a protection or change
how a step is started (`--dangerously-skip-permissions`,
`--dangerously-bypass-approvals-and-sandbox`, `--bare`, `--settings`,
`--resume` and others) are refused with or without it. The policy is in
[SECURITY.md](../../SECURITY.md#agent-settings).

**When a choice does not work.** A model the provider refuses pauses the task
as *The model is not available*; an option the installed CLI refuses, as *The
CLI did not accept an option*, before anything was sent to a model. Neither is
retried by automatic recovery. Fix the setting on *Agents*, press *Use the
current settings* on the task page, and resume.

None of these options had been confirmed by a call to an authenticated CLI
when this was written: the options and their meaning come from the CLIs' help
and documentation read on October 12, 2026 (Claude Code 2.1.295, codex-cli
0.161.0), and from scripted providers.

---

[Next · Live Activity](activity.md)
