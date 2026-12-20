[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 15. Workflow history

Since October 17, 2026 every event the engine writes to `state["history"]`
is versioned and identified (`history.py`). Four records are kept apart:

| Record | What it holds |
|---|---|
| The history, in `state.json` | What the orchestration decided or did: a run started, a step started or ended, a review was settled, the code was approved, the task paused |
| The activity journal, `activity.jsonl` | What the agents and the test runner showed while they worked (section 11): an observation, never an answer and never evidence |
| The evidence ledger, `evidence.jsonl` | What was verified, by whom and on which files, and what stopped counting (section 14) |
| The findings, `state["findings"]` | The identity and the history of each problem the reviews reported (section 14) |

History cannot prove success. `adaptive.integrity` and `execution.record_lost` can refuse an unsafe restart when history shows a missing or inconsistent record. Neither reconstructs a budget or a progress count from events.

```json
{
  "version": 1, "id": "WE-0014", "task_id": "T-bcf343d027e6", "event": "review_completed",
  "at": "2026-10-17T13:59:14+00:00", "iteration": 2, "phase": "review",
  "verdict": "CHANGES_REQUESTED", "evidence": "E-0005", "issues": 2,
  "finding_ids": ["RF-002", "RF-003"], "new_findings": ["RF-003"], "linked_findings": ["RF-002"],
  "unrecorded_issues": 0
}
```

| Field | What it holds |
|---|---|
| `version` | The schema of the event: 1 |
| `id` | `WE-` and a number of at least four digits: unique in the task, in the order of the list, never given twice once saved |
| `task_id` | The task the event belongs to (`state["id"]`) |
| `event` | What happened, as before |
| `at` | When it was recorded: UTC, PatchRondo's clock, to the second, as before |
| `iteration` | The iteration of the task, as before |
| `phase` | The phase the task was at when the event was recorded (`complete` for `task_completed`) |
| `run_id` | Since December 20, 2026, only in an event a run recorded: the run, `R-` and 16 hexadecimal digits ([below](#runs-and-what-their-calls-used)) |
| `truncated` | Only in an event a detail of which was cut: the path of each list or object cut (`finding_ids`, or `table.rows` inside a detail) and how many entries it had |

`history.append` sets these from the state and the clock. A detail named
like one of them raises `ValueError` and appends nothing: a mistake of the
code that calls it. The details of each kind of event are those it had, with
the references below. Text is cut at 600 characters and passed through
`redact`, and a text that was cut says so itself (`… [+N characters]`). A
list or an object keeps its first 100 entries, over three levels, and is
never cut without saying so: `truncated` names it with its whole length,
and one past the third level, which keeps nothing, with the number of
entries it had (since October 17, 2026; until then a list was cut without a
mark). `truncated` names at most 100 paths. A value JSON cannot hold is
written as text, and a number that is not finite as null. Both writers of
the history call it, `core._event` and
`recovery._audit`, so the events of quota recovery, `recovery_wait_started`
of a waiting supervisor included, are numbered with those of the engine.

## References

| Event | What it names since October 17, 2026 |
|---|---|
| `review_completed` | `evidence`: the `review` record of the ledger. `issues`. `finding_ids`: the findings its issues were recorded under (`Findings.observe`), split by the `finding_link` of the issues into `new_findings` (`new`) and `linked_findings` (`explicit` or `identical`). `unrecorded_issues`: issues recorded under no finding, because the findings could not be read or no ID was left. `normalized` when the backend settled the verdict (`code_change_named`, `no_code_change_requested`), beside `reported`, the verdict as answered |
| `code_approved` | `pending_verification`: the developer's findings this approval made `PENDING_VERIFICATION`, an empty list when none |
| `task_completed` | `pending_verification`, when the run that completed the task approved the code and that approval made findings wait for a verification: `code_approved` is not written then |
| `evidence_invalidated` | `invalidations`: the `invalidation` records written, which name what stopped counting |
| `evidence_ledger_restarted` | `evidence`: the `restart` record of the new ledger |

`code_approved`, `evidence_recorded` and `authorization_decided` already
named their record in `evidence`; `task_paused`, `task_blocked` and the
other events are unchanged. No event takes words from an agent: not the
summary of a review, not the description of an issue, not a handoff. A
verdict is the one `parse_review` and `settle_review` validated, finding IDs
are those PatchRondo gave and `observe` recorded, criterion IDs come from
the task's record. Lists hold IDs, never copies of findings, criteria or
records.

A reference is only a reference. `review_completed` says that a review was
settled with that verdict, not that the code is right; `development_completed`
says that a step ended, not that a problem is gone; a finding a review does
not list is not resolved, and no event says `RESOLVED`. Whether the record
an event names still counts is the ledger's to say: after an invalidation
the event names it as before, and after a restart the new ledger numbers its
records apart (`E2-0001`), so an ID an event names never comes to mean
another record.

## Runs and what their calls used

Added December 20, 2026 (Phase 3, Steps 03 and 04). The fields below are
additions. `version` is still 1, no event was renamed, and no older event is
given a field it did not have.

**Run.** Every event a run records carries the same `run_id`
(`history.of_run`): `run_task`, a request for tests, and a supervised run with
every retry it waits for. What the user records between runs, such as a check
or an authorization, carries none. The ID is kept in a context variable, so a
request to the dashboard on another thread is never put in a run. On native
Windows it is the ID of the stop channel too; the `run` of `run_started`
keeps its own meaning there, and the `run` of `tests_started` is still the ID
of the verification runner.

**Who was called.** `development_started`, `review_started` and
`test_draft_started` name the step's `provider` beside its configured `model`
and `effort`.

| Detail | What it holds | When it is missing |
|---|---|---|
| `cli_version` | The version the CLI printed at this run's last environment check. A request for tests has it in the event that ends it, because the check follows the one that starts it | No check was made, providers are simulated, or the CLI printed another form. It is never taken from an earlier run |
| `retrieved` | The excerpts of the project put in the prompt: `path`, `lines` and the first 12 digits of the SHA-256 of their text. Never the text. An empty list when nothing matched | Retrieval is off, or failed: `retrieval_failed` then follows |

**What a call used.** A recorded call says it in `attempt_ended`. A call of a
task without an execution record says it in `call`, inside the event that ends
its step: `development_completed`, `review_completed`, `test_draft_completed`,
`test_draft_failed`, or `task_paused` when the call failed or its step never
completed. `call` is absent when the CLI was not found, could not be started or
was never asked to start: no call is claimed then.

| Detail | Claude Code | Codex |
|---|---|---|
| `effective_model` | The model of the first line of its stream | Not in its stream |
| `usage` | `input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `output_tokens` of its final result | `input_tokens`, `output_tokens` and, when every turn reports it, `cached_input_tokens`, which is part of the input |
| `tokens` | The sum of the four | Input and output |
| `cost_usd`, with `cost_basis: "cli_estimate"` | `total_cost_usd` of its final result | Not reported |
| `elapsed_seconds` | PatchRondo's clock | PatchRondo's clock |

A value is recorded only when the CLI reported it in full. Otherwise it is
absent, or null where the field existed before. These rules keep an unknown
amount from being read as none, or as a real one:

- A usage in which every kind is zero, and a cost of zero, are not believed.
  The final result of a Claude session that crashed can carry both
  ([Anthropic's documentation](https://code.claude.com/docs/en/agent-sdk/cost-tracking),
  read December 20, 2026). Codex writes zeros for a turn when it received no
  count (`usage_from_last_total` in its
  [source](https://github.com/openai/codex/blob/rust-v0.161.0/codex-rs/exec/src/event_processor_with_jsonl_output.rs),
  versions 0.160.1 and 0.161.0); one such turn leaves the whole call unknown.
- An amount past what a record can count (10^15 tokens, 1,000,000 dollars) is
  not one. It is left out, and the step goes on.
- The cost of a resumed session is not recorded. It includes the session's
  earlier calls.
- `cost_usd` is computed by the CLI from its own price table. It is an
  estimate, not a bill, and a plan with a login is not charged by it.
- `usage` does not include agents the call delegated to. The commands of
  PatchRondo [do not offer delegation](providers.md).

These numbers are observations. They change no budget, admission or verdict.

**Reading a run back.** `trajectory.view` turns the history into runs, steps
and calls, and is the source of the *Runs* section of `report.md`. It reads
the state and nothing else, and the engine does not import it. Each total has
a `value`, the number of calls that reported it (`known`), that did not
(`unknown`) and that it does not apply to (`not_applicable`: a Codex call has
no turns). The `value` is null when no call reported it, and a lower bound
while `unknown` or `uncertain` is not zero. Time spent waiting for a quota
(`waits`) is kept apart from the time of the calls. A history without `run_id`
is split at each `run_started`, and the run says that it was placed by order.
Amounts saved by an earlier version are held to the rules above.

`calls` counts the calls whose process ran. `attempt_started` is saved before
the process exists, so that a crash cannot hide a call; alone it proves
nothing. What follows it decides:

| What the history holds after `attempt_started` | The call |
|---|---|
| `attempt_ended` with a `termination` other than `not_started`, or `attempt_reconciled` | Made: in `calls` |
| `attempt_ended` with `not_started` | Never made, used nothing |
| Neither: the run was lost, or the call is still running | `uncertain`: counted apart, and what it may have used is in no sum |

The next run usually settles an uncertain call
([reconciliation](process-supervision.md)). One without an end that the user
released stays uncertain.

`retries` counts the retries the recovery made (`recovery_retry_started`),
not how often a run started. A supervisor started again while a plan waits
therefore has its first start counted as the retry it is. In a history without
`run_id` the retry is the run that follows the event.

`problems` lists what does not hold together: an entry that is not an event,
an event of another task or of a newer version, an ID given twice (counted
once), IDs out of order, a call without a step or without a start, a run
without an end. Nothing is repaired.

`tests/evaluation_cases.py` holds the first evaluation cases: tasks with
scripted agents whose outcome, calls, findings and stagnation count are known.
`tests/test_trajectory.py` runs them and checks that the saved history alone
gives the same account.

## IDs, checkpoints and Resume

An event is appended to the state in memory and saved with the checkpoint
that follows it (`_save`, or `save_json` in the interface's operations and
in a waiting supervisor), in the same atomic write as the rest of
`state.json`. Only `state.json` holds event IDs: the ledger, the journal and
the findings do not. The number of a new event is past every ID of the
history and past its length, so an ID that was saved is never given again;
an event lost with a checkpoint that was never saved leaves its number free,
since nobody saw it.

- A Resume with nothing to do (sections 2 and 4: `tests_disabled`,
  `awaiting_validation` or `awaiting_authorization`, `acceptance_unreadable`)
  returns the saved state before any event, and uses no ID.
- A run that pauses saves the events it had, and the next run numbers on
  after them.
- A process that ends between two checkpoints loses the events since the
  last one. The next run does not write them afterwards: an event describes
  what was recorded when it was written, and nothing is reconstructed.
- `state.json` and `evidence.jsonl` are two files written one after the
  other, with no transaction across them. A ledger record whose checkpoint
  was never saved, such as a review recorded just before the process ended,
  is named by no event; an `invalidation` record can exist without its
  `evidence_invalidated`. The ledger stays the authority for evidence, and
  the next run judges from it.

## Older histories

Events written before have `at`, `event`, `iteration` and their details.
They are read as they are and never rewritten or given IDs; the report, the
interface and the tools read the same fields from both. The first new event
of such a task is numbered after the length of its history: `WE-0011` in a
task with ten older events.

## The four records read together

Since October 17, 2026 one review can be followed through all four, and
each link has its way back:

```text
review_completed WE-…  --evidence-->      review record E-… (verdict, iteration, outcomes per AC, findings)
                       --finding_ids-->   findings RF-… (reported_in names E-…; Findings.reviews names E-… once)
code_approved WE-…     --evidence-->      the approving E-…; pending_verification -> findings whose verification is that E-…
criteria AC-…          --evidence-->      ledger records that count now; acceptance.code.evidence -> the approving E-…
```

A record an event names may live in a ledger `evidence.restart` put aside:
IDs are numbered apart for each ledger (`E-`, `E2-`, …), so the ID alone
finds it. A `review` record named by no event is one whose checkpoint was
never saved: no finding names it and `Findings.reviews` does not hold it.
`tests/test_coherence.py` rebuilds every review of a task this way after
whole runs, crashes before and after each checkpoint, a quota pause, a ledger
invalidated and started again, the iteration limit, and a task as the sources
from before findings and workflow events left it, and checks each link in
both directions.

What people read shows these links as saved, and nothing beyond them. The
history of `report.md` gives each event its ID and the verdict, records and
findings it names (`verdict`, `evidence`, `finding_ids`,
`pending_verification`, `invalidations`); a list the event saved in part says
so, "(this event lists 100 of 120)". The issues of the last review, in the
report and on the task page, show the finding each was recorded under and
whether an earlier review reported it. On the page, an event saved in part
says which lists were cut and how long each was, and tests are shown as
passed only when the event holds its whole list of statuses and each one is
`passed`. An entry of the history that is not an event, or an event without
`at`, `iteration` or `event`, is shown as one, with "unknown" for what it
lacks; nothing in `state.json` is changed for it, and runs, reports and the
operations of the user go on.

## Limits

- The IDs order the events of one task; they are not a signature. Somebody
  who edits `state.json` can change or remove events, as any other part of
  the state, and nothing notices it.
- `at` has a resolution of one second; the order of the list is the order of
  the events.
- A call lost with its run has no usage on record. The run is shown without
  an end and its call with unknown amounts.
- An excerpt is identified by its digest, not kept. If the file changed since,
  its text can be read again only from a version that Git still has.
- A list in an event stops at 100 entries. A review of 120 problems lists
  100 of them in `finding_ids` and `new_findings`, with `"truncated":
  {"finding_ids": 120, "new_findings": 120}`; the ledger's `review` record
  and the findings keep all 120. The whole length of a list is its entry in
  `truncated` when there is one, otherwise its length. The counts beside the
  lists (`issues`, `unrecorded_issues`, `records`) are never cut.

---

[Next · 16. Verification runner](verification.md)
