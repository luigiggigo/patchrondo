[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 13. Agent settings

`agents.command` builds each ordinary step. `agents.resume_command` derives the native form and `agents.verification` builds the configuration test. All preserve the restrictions below. Legacy saved options do not guarantee command admission.

## Data

One *block* is the settings of one role played by one provider:
`{setting: value}`, sparse. One *layer* is what a level keeps:
`{role: {provider: block}}`. There are three levels:

| Level | Where | Written by |
|---|---|---|
| global | `settings` in `<workspace>/agents.json` | the Agents page |
| project | `agent_settings` in the project's `config.json` | the Agents page |
| task | `agent_settings` in the task's `state.json` | task creation, the Agents page (under the task lock) |

`agents.json` also holds the custom presets and what is known about models
(IDs the user added, and the answer of each test call with its date). Older
versions ignore the file and both new keys, and a home without them behaves as
before.

Who plays a role is not part of a block: it stays where it was (`defaults` in
`settings.json`, `agents` in `config.json`, `developer`/`reviewer` in the
task), so a role has one block per provider and keeps both.

In a block a missing key inherits, `null` asks for PatchRondo's default
against an outer value, and anything else is the value. `resolve(provider,
role, layers)` applies the levels from the farthest to the nearest and returns
every value with its source (`default`, `global`, `project`, `task`). Lists
are replaced whole, never merged.

## The table of settings

`OPTIONS[provider]` lists the settings. Each entry has a kind (`model`,
`choice`, `text`, `int`, `number`, `bool`, `list`, `path`, `paths`, `pairs`,
`args`), the CLI option it becomes, its limits, the roles that may set it and
the reason the other may not, and whether a value is *risky*. `clean_block`
validates a block against the table; the interface draws its controls from
`schema`, so a setting cannot exist on the page without existing here.

Rules enforced by `clean_block`, whatever the caller:

- A model name is letters, digits and `. _ : / @ [ ] -`, and starts with a
  letter or a digit. It can never be read as an option.
- A setting of the other role is refused. The reviewer has no tools setting,
  no MCP servers, no additional writable folders, no custom arguments; its
  Codex sandbox accepts `read-only` only; its Claude permission mode
  `dontAsk` or `plan` only.
- A risky value needs `risk_acknowledged: true` **in the same block**; a level
  cannot ride on the acknowledgement of another. The reviewer has no risky
  value that an acknowledgement opens. An acknowledgement beside nothing
  risky is dropped.
- A short value that looks like a credential (`activity.redact` would change
  it) is refused: settings are not a place for secrets.

`command` repeats the reviewer's limits on its own (`read-only`, the three
reading tools, no custom arguments, no additional folders), so a value that
somehow passed validation still cannot reach a reviewer's command.
`check_folders` refuses an additional folder that is, contains or lies inside
PatchRondo's state (the workspace and the project's state directory), and for
the developer the user's own checkout of the project.

## Custom arguments and configuration overrides

Configuration validation and command admission are separate. Older settings can retain developer `extra_args`, Claude MCP configuration, Codex profiles or unreviewed overrides. `agents.command` rejects those values even with risk acknowledgement. It rejects delegated Claude tools as well. Only reviewed configuration overrides can reach Codex, with TOML literal encoding.

Claude receives `--restricted`, `--safe-mode`, `--strict-mcp-config` and a denial of `mcp__*`. Codex always receives `--ignore-user-config`, `features.<name>=false` for each of `EXTERNAL_FEATURES`, `agents.enabled=false` and `web_search`, which is `"disabled"` unless a mode was chosen. No saved setting can put a feature back: those keys are refused.

Why each is there was measured on December 20, 2026 with codex-cli 0.161.0 (native Windows) and 0.160.1 (WSL2). `--ignore-user-config` removes the servers of `config.toml` but not those of installed plugins. The models with code mode list their tools in an input item and in the description of `exec`, not in `tools`. Those that use the second version of delegation offer it with both `multi_agent` features off and lose it with `agents.enabled=false`.

`agents.granted_tools` names what Claude may announce and use. `ClaudeStream` compares the `init` line with it before any answer: every tool must be in the list, `mcp_servers` must be an empty list and every plugin must be built in. A missing or unreadable list is a violation. Later, a tool outside the list is one too. Codex announces no tools in its stream; `mcp_tool_call` and `collab_tool_call` items are violations.

Neither set of flags certifies the effective capabilities of the installed CLI under a login. Live preflight and `OfficialCLI` independently refuse model calls. A detected unauthorized stream event triggers cancellation and rejection, without proving that earlier actions had no effects.

Before a real call can be admitted, live activity must be required, because without it nothing is compared, and an `init` line must have been read before the answer is used.

## What the CLIs offer

`doctor.discover(status)` asks an installed CLI, without a model call: the
long options its help names (`claude --help`; `codex --help` and `codex exec
--help`), and for Codex its model catalog (`codex debug models`, then
`--bundled`) and the names of its profile files. These commands go through
`providers.probe`, which accepts a fixed list of exact commands besides the
sandbox self-check and refuses while provider commands are simulated;
`discover` also refuses when the path the status check found is not a file.
The application caches the answer per executable path and version for an
hour, or until the user refreshes, and keeps it on the server.

`compatibility` gives every setting one of: `listed` (the help names its
option), `documented` (`DOCUMENTED`: the documentation names it and says the
help is incomplete), `unlisted` (the help was read and does not name it; the
page disables the setting and says so), `unknown` (the help was not read) or
`builtin` (not a CLI option). `catalog` returns the models to choose from,
each with its source (`cli`, `bundled`, `documented`, `custom`) and its test
mark. A source never means that the account can use the model.

## Freezing

A step is one role in one iteration, named `NNN:role` in the task's
`agent_runs`. `core._agent_settings` runs immediately before the event that
starts the step:

1. If `agent_runs` has a record for the step with the same provider, its
   values are validated again (`thaw`) and used.
2. Otherwise the three levels are read and validated, resolved, checked
   against the private folders, and the result (what differs from the
   defaults, the source of each value, a digest, the time) is stored. The
   record is saved in the same write as `development_started` or
   `review_started`.
3. Settings that cannot be used raise a `configuration` failure: the task
   pauses before any agent is called.

So a resume, a retry by `recovery.supervise` and a run after a crash repeat a
step with the settings it started with. The record changes in one way only:
`core.refresh_agent_settings`, called by the interface on the user's request
under the task lock, removes the record of the step the task is stopped at and
writes `agent_settings_refreshed` to the history. Records of the last sixty
steps are kept.

The frozen values travel to the adapter only if it declares `configurable`,
as the journal does with `journals`. `model` and `effort` are added to the
start event of the step, to the `started` event of each attempt in the
activity journal, and the report lists the records. The role's `instructions`
are appended to the prompt by the engine, for either provider.

A run started by the interface receives a project's state directory as its
home; `PATCHRONDO_WORKSPACE` tells it where `agents.json` is. A run started
from a terminal with a registry at its home passes that home; otherwise a
state directory under `<workspace>/projects/` finds its workspace, and any
other one is its own, as a 0.1 home.

## Failures

`unsupported_option`: the CLI exited before any event with a line naming a
refused option, and its error text names no login or usage problem.
`model_unavailable`: general wording of a refused model, checked after
authentication and quota. Neither is a `quota` failure, so recovery never
retries them. The wording of both has not been observed in an authorized run.

## Test configuration and the test call

`agents.diagnose` starts nothing: it reads the last status and the last
`discover` answer and reports installation, login, options the installed CLI
does not list, the model (a warning unless a test call confirmed it), an
effort the model does not advertise, missing folders and acknowledged risks.
`OfficialCLI.verify` refuses live configuration tests with `capability_isolation_unverified`. The simulated path models one
call with one reading tool or the read-only sandbox, in an empty private
folder, started by `app.agents_verify` only with `confirm: true`.

## Limits

- No option was confirmed with an authenticated CLI. The table was read from
  the help of Claude Code 2.1.295 and codex-cli 0.161.0 on native Windows and
  from the documentation of both, on October 12, 2026.
- Help text shows that an option exists, not which values it accepts or that
  it works in a non-interactive call. `--max-budget-usd` is Claude Code's own
  estimate of API prices and does not measure a subscription's usage.
- Claude models are a documented list of aliases. A full model ID is typed.
- Real sessions cannot resume. See the [native session design](native-session.md) for the simulated path.
- Managed settings and project-level integrations remain part of the unverified capability boundary.

- The test call tells whether one call worked at that moment; it is not a
  guarantee for a later run.

---

[Next · 14. Acceptance criteria, capabilities and evidence](evidence-engine.md)
