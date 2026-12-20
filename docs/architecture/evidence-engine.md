[Index](../ARCHITECTURE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# 14. Acceptance criteria, capabilities and evidence

Before this, a task's criteria were lines of `task.md`, the reviewer had one
verdict for everything, and every `CHANGES_REQUESTED` went back to the
developer. A release task whose developer had only file tools was asked six
times for downloads, a C++ build, real inference, archives, a pull request and
a check inside another program, while its code was correct and its tests
passed. The engine described here tells those things apart: what the code
needs, what a command can prove, what needs a decision and what only a person
can do. It lowers no standard: a criterion nobody in the workflow can satisfy
stays required and stays open.

## Data

`state.json` gains `acceptance`, written in the same atomic save as every
checkpoint:

```json
{
  "version": 1,
  "source": "task",
  "criteria": [{
    "id": "AC-02", "text": "Compile the C++ component", "required": true,
    "categories": ["BUILD"], "needs": ["build"], "toolchains": ["cpp"], "depends_on": [],
    "classification": {"source": "rules", "signals": ["compiling"], "note": "It mentions compiling"},
    "executor": "user", "verifier": "user", "proof": ["build"], "feasibility": "needs_tools",
    "requires": [{"executor": "runtime", "capability": "commands.build", "state": "absent", "source": "No command of this project runs a build"}],
    "authorization_required": false, "authorization": null,
    "status": "BLOCKED_CAPABILITY", "reason": "It needs a C or C++ compiler, and none is installed on this computer …",
    "evidence": [], "missing": ["build"], "review": {"outcome": "SATISFIED", "note": "", "iteration": 1}
  }],
  "capabilities": {"detected_at": "…", "executors": {"developer": {}, "reviewer": {}, "runtime": {}, "user": {}}},
  "code": {"status": "APPROVED", "evidence": "E-0002", "iteration": 1},
  "outcome": "AWAITING_VALIDATION", "results": ["CODE_APPROVED", "AWAITING_VALIDATION"],
  "ledger": {"count": 2, "head": "…"}, "summary": {}
}
```

Criteria are `acceptance.Criterion` dataclasses and the block an
`acceptance.Acceptance`; `load` validates every field and refuses a block it
does not know: another schema `version` (an integer, `acceptance.VERSION`),
an unknown status or category, a repeated ID, or a criterion whose `evidence`
names anything but IDs of ledger records (`E-0001`, `E2-0001`) or that is
`VERIFIED` without naming any. It also refuses a null, and any field whose
content does not have the shape this version saves (October 17, 2026): a
criterion's `review` (an outcome of `ReviewOutcome`), `authorization` (a
decision and the ledger record that holds it), `classification`,
`requires`, `toolchains` (names of `capabilities.TOOLCHAIN_LABELS`),
executor and verifier, and the block's `code`, `ledger`, `capabilities`,
`outcome`, `source` and dates. A field the block lacks takes its default; a
field it holds is never replaced by one. `refresh` never carries a saved status over,
and what shows criteria judges them against the ledger first (see "Shown as
the ledger has them"). IDs are
`AC-01`, `AC-02`, … in the order the criteria were given, and never change.
A task without criteria has one, about its description.

Three questions are kept apart for each criterion:

| Question | Fields | Decided by |
|---|---|---|
| What kind of work or check is it? | `categories`, `needs`, `toolchains`, `classification` | Fixed rules over its text, or its author |
| Who could do it and verify it here? | `executor`, `verifier`, `proof`, `requires`, `feasibility` | The capabilities detected for the task |
| Is it verified? | `status`, `reason`, `evidence`, `missing` | The evidence ledger |

Categories: `CODE`, `TEST`, `BUILD`, `INTEGRATION`, `EXTERNAL`, `PUBLISHING`,
`MANUAL`; a criterion may have several, and none when it could not be
classified. Statuses: `PENDING`, `IN_PROGRESS`, `VERIFIED`, `FAILED`,
`BLOCKED_CAPABILITY`, `AWAITING_AUTHORIZATION`, `AWAITING_MANUAL_VALIDATION`,
`UNKNOWN`. Feasibility (`automatable`, `needs_tools`, `needs_authorization`,
`manual`, `unknown`) is not a status: a criterion that can be automated is
verified only by its evidence.

## Classification

`acceptance.classify` applies a fixed list of patterns to the text, in English
and in Italian, the two languages criteria had been written in on October 13,
2026. A rule only says that a criterion asks for more than a change to the
code: a download or a dependency (`EXTERNAL`), a commit, a pull request or a
publication (`PUBLISHING`), compiling, packaging or a checksum (`BUILD`),
passing tests (`TEST`), another program or a real environment
(`INTEGRATION`), a check by a person (`MANUAL`). A text that matches nothing
is a criterion about the code. Wording about licences, rules of a platform or
compliance, with nothing that says who can check it, is left unclassified:
status `UNKNOWN`, with the reason.

The author decides over the rules: a criterion may start with tags
(`[manual]`, `[build]`, `[external]`, `[publishing]`, `[integration]`,
`[test]`, `[code]`, `[optional]`), and the API accepts
`{"text", "required", "categories", "depends_on"}` instead of text. No model
classifies anything. The reviewer can only make a criterion ask for more than
the rules did (below).

## Capabilities

`capabilities.detect` reports what each of four executors can do. A capability
belongs to one executor, never to the task: a developer without a shell does
not stop a criterion that asks for passing tests, because running them is a
capability of the runtime.

| Executor | Read from | Examples |
|---|---|---|
| `developer` | Its agent settings, frozen for the step or resolved now | Claude: tools of `--tools` (file tools by default, so no shell); Codex: its sandbox mode. Network, commit and push are absent whatever is set: the developer's prompt forbids them |
| `reviewer` | Its fixed read-only configuration and the last environment check | Reads; never writes. A sandbox check that passed on a live run makes that `verified` |
| `runtime` | `tests.*` of the project, PATH | `commands.tests`, `commands.build`, `commands.package` from the configured commands, with the consent; SHA-256 of a file; toolchains found with `shutil.which`. Never the network, never Git writes |
| `user` | Nothing | Consent and manual checks on request; what the person has outside the project is `unknown` |

States: `verified` (observed on this computer), `declared` (follows from a
configuration PatchRondo passes or enforces), `absent`, `unknown`. Nothing is
started to find out: a toolchain is looked for on PATH and never run. What a
configured command does is read from its own words (`capabilities.covers`:
`cmake`, `make`, `cargo build`, `npm run build`, `python -m build`, …), so a
project that adds its build to `tests.commands` gives the runtime the
capability to prove a build, under the consent the project already gave.

Detection grants nothing. Agents get tools only through their agent settings
with the acknowledgement (section 13), and commands run only with
`tests.enabled` and `tests.trust_acknowledged`.

## Planning

`Acceptance._plan` gives each criterion its kinds of `proof` from what it
needs:

| Need | Proof | Done by | Verified by |
|---|---|---|---|
| a change to files | `review` | developer | reviewer |
| passing tests | `test` | PatchRondo | PatchRondo: the whole run of the project's commands passed |
| a build, a package | `build`, `package` | PatchRondo when a configured command covers it; otherwise the user | that command's result, or a check by the user |
| a checksum, another program, a real environment, a person | `manual` | the user | a check by the user |
| a download, a commit, a publication | `manual`, after an authorization | the user | a check by the user |

The preflight is this plan with an empty ledger. `create_task` computes and
saves it; `core.preflight` and `POST …/criteria/preview` compute it for a task
that does not exist yet. It never stops a task from being created.

## Evidence

`<task>/evidence.jsonl` is append-only. Each line is one record:

```json
{"id": "E-0001", "seq": 1, "at": "…", "kind": "command", "executor": "runtime", "result": "passed", "exit_code": 0,
 "command": ["python", "-m", "pytest", "-q"], "covers": ["tests"], "run": "001-3f9c2a1b", "of": 1, "criteria": [],
 "log": "iteration-001/3f9c2a1b-test-01.log", "log_sha256": "…", "iteration": 1, "fingerprint": "…", "base": "…",
 "scope": "code", "check": {"version": 1, "id": "command-1", "type": "test", "adapter": "exit_code", "…": "…"},
 "prev": "", "hash": "…"}
```

A `command` record written by the verification runner carries `check`, what
the runner observed (section 16); one written before it, or with
`PATCHRONDO_VERIFICATION=0`, has none and names `iteration-001/test-01.log`.

| Kind | Written when | By |
|---|---|---|
| `command` | A configured check of the project ran in the test stage, or was refused before it started | `verification.Runner`, as each check ends (`_record_commands` with the runner switched off) |
| `review` | A review was parsed and settled | `_record_review` |
| `manual` | The user attached a check: what was done, a reference or a file hashed by PatchRondo, passed or failed | `attach_evidence` |
| `authorization` | The user granted or denied an operation | `decide_authorization` |
| `invalidation` | Earlier records stopped counting | `_sync`, `_validate_stage` |
| `restart` | The ledger was started again after failing its check | `evidence.restart` |

Each kind has one executor (`evidence.EXECUTORS`): `append` fills it in
when it is left out and refuses any other, and a `command` record says one
of `passed`, `failed`, `error`, `blocked` or `timeout`. So a record of a
command is the runtime's whatever a caller passes; what an agent says about
a command never reaches the ledger at all. Writers of one ledger take turns
(`storage.FileMutex` on `evidence.jsonl.lock`, held for one append), so two
writers never give two records the same number; the task lock still
serializes everything a run does.

`fingerprint` is the digest of the task's files the record was made on
(`gitops.fingerprint`), `base` the commit the task started from. `prev` and
`hash` chain the records: a record that was changed, removed or inserted is
found when the file is read, and from that record on nothing is trusted. This
makes silent edits visible; it is not a signature, and the files belong to the
user. The task state keeps the count and the last hash it saw, so a shortened
ledger is noticed too. A ledger that fails is put aside unchanged
(`evidence.damaged-<n>-<time>.jsonl`), a new one starts with a `restart`
record and numbers its records apart (`E2-0001`), and what the old one
verified has to be verified again.

Every line is read as untrusted data (November 7, 2026). Besides the chain,
`evidence.parse` stops trusting the ledger, with a problem named, at a record
that takes the ID of an earlier record (one ID, one record: a later one could
otherwise stand for an invalidated one), at an `invalidation` whose `of` is
not a non-empty list of text, and at a line nested more than
`evidence.MAX_DEPTH` (64) levels deep, which "cannot be read" like a line
that is not JSON (the writers nest fewer than 10). A malformed invalidation is
never read as naming nothing: what it does name of earlier records still
stops counting, the ledger's problem makes the gate `ERROR`, a run starts
the ledger again, and a task state that saw it is no longer anchored, so
none of its records counts for that state. An `of` that is well formed keeps
its meaning: IDs of earlier records stop counting, an ID of no earlier record
names nothing, a repeated one counts once. `append` refuses to write an
invalidation whose `of` is not a non-empty list of text. Fields that writers
fill with lists (`criteria`, `covers`, `artifacts`, `of`) are read through
`evidence.listed`: a value of another shape names nothing, so it can verify
nothing, and is never iterated or hashed; an invalidation's `cause` or
`reason` that is not text gives the plain cause `INVALIDATED`. Records of a
shape this version does not write (`sound`) stay in a chain that holds them
and are never proof.

Records are never edited. When the fingerprint of the files changes, records
with `scope: "code"` made on other files are named by an `invalidation`
record; a record with `artifacts` is invalidated when one of the files it
named is gone or no longer the file that was hashed; a command record, when
the configuration of its check, the inputs it declares or its environment
changed ([section 17](provenance.md#17-provenance-and-invalidation)). A check of a download
has `scope: "independent"`; a decision of the user does not depend on files.
The developer's step invalidates what was verified on the files as they were,
which is how a criterion goes back from `VERIFIED` to open.

## Verification

`Acceptance.refresh` judges every criterion again from the ledger; nothing is
carried over from the previous judgement. A criterion is `VERIFIED` when each
kind of proof it needs has records that count, the criteria it depends on are
verified and, for an operation that needs consent, the user's last decision
is a grant. Otherwise its status says what is missing, in this order: waiting
for another criterion; being developed; a change to the code asked by the
reviewer, or a command or a check that failed (`FAILED`); a command of the
project that gave no result, an error, a timeout or a check that could not
start (`PENDING`, with that reason: nothing was learned about the code); a decision
(`AWAITING_AUTHORIZATION`, also when the project's commands are configured
and not allowed); a missing program or command (`BLOCKED_CAPABILITY`); a
check by the user (`AWAITING_MANUAL_VALIDATION`, or `UNKNOWN` for an
unclassified criterion); the review or the commands that have not run yet
(`PENDING`).

## The review, settled

`Acceptance.settle_review` validates a parsed review against the plan:

- An outcome for an unknown or repeated criterion is counted in
  `ignored_criteria` and not applied.
- `CODE_CHANGES_REQUIRED` counts only for a criterion that a change to the
  files can satisfy (`Acceptance.for_reviewer`: one that needs `edit`, also
  after a review handed it over). For a criterion the plan gives to the user
  or to the project's commands it is kept with the criterion as the
  reviewer's opinion, listed in `refused_changes`, and changes neither the
  verdict nor the plan.
- `APPROVED` with a criterion of the reviewer marked `CODE_CHANGES_REQUIRED`
  becomes `CHANGES_REQUESTED` (`normalized: "code_change_named"`).
- `CHANGES_REQUESTED` with no issue about the code and no
  `CODE_CHANGES_REQUIRED` outcome that counts, while at least one criterion
  was handed over or had its change refused, and every criterion of the
  developer is `SATISFIED` or handed over, becomes `APPROVED` (`normalized:
  "no_code_change_requested"`, `reported_verdict` keeps the answer). It asked
  nothing the developer can do, so nothing is sent to the developer. `BLOCKED`
  is never changed.
- An outcome that hands a criterion over (`VALIDATION_REQUIRED`,
  `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED`, `MANUAL_ACTION_REQUIRED`,
  `NOT_ASSESSED`) replaces the review of the code by a check of the user as
  its proof, until a later review judges the code itself. This is the only
  way a model changes a plan, and it only asks for more.
- `SATISFIED` for a criterion that the reviewer does not verify is kept with
  the criterion and proves nothing.
- An approval, as answered or as settled, that gives no outcome to a
  criterion the reviewer verifies (one that needs a reading of the code,
  `Acceptance.for_reviewer`) raises `IncompleteReview` when the task needs an
  outcome for each (`explicit_outcomes`: every task whose criteria were given
  when it was created). Nothing of the answer is applied or recorded; the
  loop pauses at the `review` checkpoint with `invalid_review`, and a Resume
  asks for the review again. A request for changes and `BLOCKED` approve
  nothing and are not held to it.

A `review` record proves a criterion only through the outcome it gives that
criterion. An approval covers a criterion it did not list only in a task read
back from its `task.md`, and in every other task `refresh` withdraws the
approval of the code whose record leaves a criterion of the reviewer without
an outcome (an approval saved before each one needed its own).

These decisions come from the structured answer, never from its prose.
`feedback.md` then holds the issues about the code and the outcomes of the
developer's criteria; what is open outside the code is listed apart, under
"Not work for the developer", and the developer's prompt names the criteria
that are its work and those that are not. A criterion whose change was
refused is listed apart; an observation is in neither list.

## Findings of the reviews

Since October 17, 2026 each issue of a validated review is recorded as a
finding (`findings.py`) with an ID of its own, `RF-001`, `RF-002`, …, or
linked to a finding an earlier review reported, so that a problem reported
again in other words is not taken for a new one. Findings are the ground a
later detection of progress can stand on; they decide nothing now. The
verdict, the test gate and the criteria decide as before:
`tests/test_findings.py` keeps the events, verdicts and criteria of a
scenario as recorded with the sources from before findings, and checks that
the same answers lead to them.

`state.json` gains `findings`, saved in the same atomic write as the
checkpoint of the review, once a review has reported an issue:

```json
{
  "version": 1, "next": 3, "reviews": ["E-0002", "E-0004"],
  "items": [{
    "id": "RF-001", "kind": "CODE_CHANGES_REQUIRED", "path": "feature.txt", "criterion_id": "AC-01",
    "severity": "high", "description": "Still no newline at the end",
    "owner": "developer", "actionable_now": true, "blocking": true, "status": "OPEN",
    "first_seen_iteration": 1, "last_seen_iteration": 2, "reported_in": ["E-0002", "E-0004"],
    "verification": null, "claimed": null, "path_key": "5f2c…", "words_key": "a91e…", "unknown_criterion": null
  }]
}
```

| Field | What it holds | From |
|---|---|---|
| `id` | `RF-` and a number: unique in the task, never given to another problem | PatchRondo |
| `kind`, `path_key`, `criterion_id` | The identity: the kind of the issue (null for an answer without kinds), the SHA-256 of the whole file it named without a line after it, the criterion of the task it named | The issue, checked |
| `unknown_criterion` | What the issue gave as its criterion when the task has no such criterion, shortened; `""` for a finding saved without a criterion before this field existed. Either way the finding is never linked | The issue, checked |
| `path`, `severity`, `description` | As last reported; `path` and `description` shortened to be shown (300 and 600 characters) and never compared | The issue |
| `words_key` | The SHA-256 of the whole last description, spaces and case aside; null for one without words | PatchRondo |
| `owner` | `developer` for `CODE_CHANGES_REQUIRED` or no kind (what goes back to the developer), `nobody` for `OBSERVATION`, `user` for `MANUAL_ACTION_REQUIRED`, `APPROVAL_REQUIRED` and `CAPABILITY_BLOCKED`, the criterion's verifier for `VALIDATION_REQUIRED` (`runtime` or `user`), otherwise `unknown` | A fixed rule |
| `actionable_now` | Whether that owner could act when it was last reported: the developer can write files, the runtime's criterion is `automatable`, a person can, except for missing tools | A fixed rule |
| `blocking` | Whether, as last reported, the task needed a correction or a check for it before it could be done: a change the code needs (`acceptance.requires_change`), or a `VALIDATION_REQUIRED`, `CAPABILITY_BLOCKED`, `APPROVAL_REQUIRED` or `MANUAL_ACTION_REQUIRED` issue about a required criterion that was not verified. Never an observation, nor an issue about an optional criterion or about none | A fixed rule |
| `status` | `OPEN`, `PENDING_VERIFICATION` or `RESOLVED` | PatchRondo |
| `first_seen_iteration`, `last_seen_iteration` | The iterations of its first and of its last report | PatchRondo |
| `reported_in` | The `review` records of the ledger that reported it | PatchRondo |
| `verification` | The record a status beyond `OPEN` rests on: `{"review", "iteration"}`. A finding reported again is `OPEN` and keeps it: an approval had left it out before | PatchRondo |
| `claimed` | An ID the reviewer gave the issue that was refused, and why | PatchRondo |

`reported_in` is not called evidence: those records prove that a review
reported the problem, not that it exists or that it is gone. `nobody` is an
owner of its own because an observation asks for nothing, of anybody. The
issues of the saved review carry `finding_id`, the finding they were
recorded under, and `finding_link` (`new`, `explicit` or `identical`); a
refused claim stays as `claimed_finding_id` with `finding_refusal`. Values
the reviewer gave these fields are dropped first. The `review` record of the
ledger names the findings of its issues (`findings`).

- The reviewer is shown the findings with their IDs, at most 40, those
  reported last first, as earlier reviewers' words: data, not instructions.
  It is asked to give an ID back in `finding_id` when an issue reports one of
  them again, with the same kind, file and criterion.
- An issue is linked to an earlier finding only when its `finding_id` names a
  finding of the task with the same kind, file and criterion, which no other
  issue of the review took (`./a.py:12`, `a.py#L3-L9` and `.\a.py` all name
  `a.py`); or, without a `finding_id`, when exactly one finding has the same
  kind, file, criterion and description, spaces and case aside. Nothing is
  matched by similarity. Any other issue is a new finding, which keeps a claim
  it made, refused, with the reason: not an ID, an ID the task does not have,
  another kind, file or criterion, or an ID another issue took.
- A criterion is compared only when it is known. A missing, null or empty
  `criterion_id` names no criterion; any other value that is not a criterion
  of the task (`AC-999` in a task with `AC-01` only, a number) is not taken
  for none. Such an issue is linked to nothing, by its ID or by its words (a
  claim is refused: "the issue names a criterion this task does not have"),
  and the finding it becomes keeps the value in `unknown_criterion` and is
  never linked either. A finding saved without a criterion before the field
  existed may have come from such an issue, since both were saved as none:
  it is read with `unknown_criterion` `""`, never linked, and its history
  stays as it is.
- The file and the words are compared whole, through the SHA-256 of their
  normalized text (`path_key`, `words_key`). `path` and `description` are
  shortened copies kept to be shown, and two values that differ only past
  what they keep are two problems. A finding saved before the keys existed
  gets them from those copies only where `clip` cut nothing off; otherwise
  the key is null, the finding is never linked through it (an ID claimed for
  it is refused: its file "was saved shortened"), and its history stays as it
  is.
- A new finding is numbered past every ID of the saved findings and every
  finding ID in the `findings` field of the records of the task's ledger and
  of each ledger `evidence.restart` put aside (`evidence.ARCHIVED`). The
  field is read in the text of each line, whatever state the line is in: a
  record cut short by a crash, or damaged, is read up to where its list or
  the line ends. Other text, a summary the user typed or a reason, is not
  searched: inside a JSON string a quote is always written `\"`, so not even
  the key of the field written out in a summary matches, and an ID quoted
  there (`RF-999999`) takes no number. The files are only read: nothing read
  there counts as evidence. An ID written by a review whose state was never
  saved, because the process ended in between, is therefore not given again,
  also after that ledger was found damaged and started again. A ledger that
  cannot be read leaves the review without findings (`findings_not_recorded`):
  which IDs are taken would not be known.
- A review is recorded once (`reviews`), and recording never changes the
  identity of a finding.
- A finding a review does not mention stays as it was. When a review approves
  the code, the developer's open findings it did not report become
  `PENDING_VERIFICATION`, naming that review; a later report makes one `OPEN`
  again. No finding becomes `RESOLVED`: an approval is the reviewer's
  judgement about the code as a whole, and no record yet verifies that one
  problem is gone. `load` refuses a status beyond `OPEN` that names no
  record.
- `load` refuses a null, another `version`, a repeated ID, a `next` at or
  below an ID in use and any field of another shape. Such a record is never
  replaced: the review goes on as it would without findings, its issues
  linked to nothing (an ID the reviewer gave stays as `claimed_finding_id`),
  its ledger record naming none, and the history records
  `findings_not_recorded`. A state without the key has no findings and is
  read and run as before.
- At most 1000 findings are kept for a task, and no number past 999999 is
  given; an issue past either stays in its review without an ID.

## In the loop

```text
create_task          criteria classified, capabilities detected, plan saved (the preflight)
run start            _sync: a task without a record gets one from its task.md, nothing verified
                     a record this version cannot read -> paused: acceptance_unreadable, nothing replaced
develop              developer told which criteria are its work; afterwards evidence on the old files is invalidated
test                 one `command` record per command; criteria that commands prove are judged
review               reviewer given criteria, capabilities, evidence and findings; answer settled; issues recorded as findings; `review` record
  code approved      every required criterion verified -> done
                     otherwise                          -> phase `validate`, paused: awaiting_validation | awaiting_authorization
  not approved       feedback -> develop (next iteration), or blocked at the iteration limit, as before
validate (a run)     nothing changed                    -> the saved state is returned: no event, no check, no call
                     every required criterion verified  -> done
                     a check by the user failed         -> feedback, develop (next iteration)
                     evidence of commands or review missing (files or commands changed, ledger restarted) -> test
```

Results kept apart from the five statuses of the workflow: `code`
(`PENDING`, `CHANGES_REQUIRED`, `APPROVED`) and `outcome` (`IN_PROGRESS`,
`AWAITING_VALIDATION`, `AWAITING_AUTHORIZATION`, `RELEASE_READY`); `results`
lists what holds, such as `["CODE_APPROVED", "AWAITING_VALIDATION"]`. A task
that went back to `test` from `validate` with its files unchanged is not
reviewed again: the review that approved these files still counts, and only
the commands run. If they fail, the approval is withdrawn. An approval
withdrawn because its review left a criterion without an outcome sends the
run back to `test` too, and there the code is reviewed again, without a
development step.

## What a person does

Three operations, in `core.py`, each under the task lock, none calling an
agent or a command and none changing the status of the task:

| Operation | Route | Rule |
|---|---|---|
| `attach_evidence` | `POST …/criteria/AC-nn/evidence` | Only for a criterion a person may verify, never in place of the review or of the tests. A statement alone is refused: a passed check names a reference or a file. A failed check goes to the developer at the next run, once |
| `decide_authorization` | `POST …/criteria/AC-nn/authorization` | Only for a criterion about an operation that needs consent. A grant needs `confirm: true`. Nothing is run either way: the operation stays the user's, and its evidence too |
| `recheck_acceptance` | `POST …/criteria/check` | Detects capabilities again and judges the criteria from the ledger |

With `resume: true` the interface starts a run only when that run would
complete the task without calling an agent (`completes`). The command line
has the same three: `patchrondo criteria`, `evidence`, `authorize`.

## Shown as the ledger has them

The task page, the list of tasks and `patchrondo criteria` run no step, yet
they show statuses. They judge a copy of the saved record in memory against
the ledger as it is (`acceptance.judged_now`, `refresh` on a copy) and write
nothing. A `VERIFIED` whose records were invalidated, or are no longer read
intact, since the last save is therefore not shown as verified: its reason
says it was saved as verified and the ledger does not confirm it now. What
was saved is kept apart: `saved_status` for each criterion and `saved`
(`outcome`, `code`, `updated_at`) in the view, "(saved as …)" on the command
line. A ledger that no longer holds, unchanged, the records the saved record
was judged from (`Ledger.anchored` against its `ledger` count and head: fewer
records, or one of them changed) confirms nothing there. The record that is
gone may be the invalidation the last judgement counted, so
`evidence.Ledger.for_state` gives a copy in which no record is trusted, with
the problem named; the page lists every record as not trusted, and the
counts and results are those of a ledger with nothing in it. The next run or
*Check again* starts the ledger again (see "Evidence"); reading it touches
nothing. The list keeps its counts while `state.json` and the ledger keep their
signatures. Evidence about files that changed is not invalidated there: that
needs the fingerprint of the files, which a run or *Check again* takes and
puts on record in the ledger. `report.md` shows the criteria as the engine
judged them when it wrote the report.

## Older tasks

A state without `acceptance` is a task created before criteria were tracked.
A state with `"acceptance": null` is not: `load` refuses the null like any
record it cannot read.
A task that ended is returned as it is by `run_task`; the interface lists its
criteria as written and says nothing about them. A task that runs again gets
its criteria from `task.md` (`acceptance_planned`, `source: "task.md"`), with
nothing verified: saved test results and a saved review were never evidence,
so a review that was about to start waits for the tests to run again. Such a
task keeps the answers from before outcomes (`explicit_outcomes` is false):
an approval covers a criterion it did not list. The
schema is versioned (`acceptance.VERSION`, `evidence.VERSION`). Only a task
with no record at all is planned from its `task.md`. A record that `load`
refuses, one written with a later schema version included, is never replaced
(October 17, 2026): a later version may have criteria `task.md` does not
list, and `task.md` never holds what an author set beyond the text. The run
pauses with `acceptance_unreadable` before any agent, environment check or
project command; the record and the ledger stay as they were, `report.md`
says nothing about the criteria, and the three operations of the user are
refused. A Resume while the record still cannot be read returns the saved
state: no event, no check, no call. Opened with the version that saved it, or
with the `state.json` that held it put back, the task goes on where it
stopped.

## Limits

- The runtime runs only the commands a project configured and allowed. There
  is no separate executor for builds, packaging, downloads or publication: a
  criterion that needs one is done by the user, or by a command the user adds
  to the project's commands.
- An authorization is a recorded decision. It gives nobody a permission.
- Classification is a list of patterns. It can be wrong in both directions; a
  wrong guess is corrected with a tag when the task is created, not afterwards.
- A check by the user is the user's statement with a reference, or a file
  PatchRondo hashed. PatchRondo does not open the reference.
- The ledger shows edits; it does not prevent them.
- The extended review schema had not been confirmed with a call to an
  authenticated CLI on October 13, 2026.
- Findings are linked by an ID the reviewer gives back or by the same words.
  A reviewer that describes a problem again in other words without its ID
  makes a new finding: nothing guesses. No finding becomes `RESOLVED` yet.
  The fields `finding_id` and `criterion_id` of the review schema had not
  been confirmed with a call to an authenticated CLI on October 17, 2026.
- `blocking` describes the task as it was when the finding was last
  reported, and nothing reads it to decide. A finding saved before its
  definition was corrected on October 17, 2026 keeps the value it was saved
  with until it is reported again.

---

[Next · 15. Workflow history](history.md)
