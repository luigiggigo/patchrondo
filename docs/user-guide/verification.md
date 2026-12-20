[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Verification Center

The **Verification** tab of a task answers, from what PatchRondo recorded:
is the task complete, and if not, why, and what can you do about it. It
shows; it never decides. Only the completion gate completes a task, and only
a run does that.

At the top, Rondo and one sentence say where the task stands, beside the
gate's decision in words and its code:

| Decision | In words | What it means |
|---|---|---|
| `PASS` | Can be completed | Every condition holds; completing calls no agent |
| `PENDING` | Work in progress | The agents or the project's checks still have work to do |
| `BLOCKED` | Needs you | A decision, something missing, or a check by a person |
| `NEEDS_REVERIFICATION` | Verification to repeat | Evidence it relied on no longer counts for the files as they are |
| `FAIL` | Changes needed | The review asked for a change, or a required check failed |
| `ERROR` | Cannot conclude | The evidence does not hold together; nothing can be concluded |

The decision is the one the engine saved at its last checkpoint. Each time
the tab is shown, the page compares it with the task as it is now: the
evidence ledger, the task's files (fingerprinted again) and the configured
checks. When one of them changed after the evaluation (evidence recorded by
you or by another session, a file edited outside PatchRondo, a test command
changed), the page says *Not current*, names the cause and offers
**Evaluate again**, which calls no agent; *Complete the task* is not offered
then, whatever the saved decision was. When the files cannot be read or the
configuration cannot be read, it says *Not confirmed* and does not offer
completion either. A completed task keeps the gate it was completed with, as
history. A task that never ran, or was created before the gate existed,
shows *Not evaluated*: nothing is said about it in retrospect. Completing is
decided again by PatchRondo on the files as they are when you press it.

Below it, four figures keep apart what is easy to confuse: the **code
review** (the reviewer's verdict about the code, which does not complete a
task), the **required criteria** verified, the **evidence that counts**
(records, not criteria), and what **needs attention** (verifications to
repeat, criteria waiting for you).

- **What you can do now** lists only what PatchRondo carries out, with what
  each one calls: *Attach the evidence*, *Authorize or decline*, *Complete the
  task*, *Resume* (with the usual confirmation, since it could use your plan
  quota), *Check again*, *Open settings*, *Export evidence*. A disabled action
  says why. None of them marks a criterion as verified: evidence does.
- **Why this task is not completed** lists the gate's conditions in order of
  precedence, each with its reason in words, its code, the criteria and the
  evidence it names (a click opens the record), the findings it reports and
  the evaluation ID, time, files and ledger it was decided on.
- **Acceptance criteria**: each criterion's status, why, who verifies it, the
  evidence that counts for it and the records about it. An optional one says
  *never blocks completion*.
- **Evidence explorer**: every record of the ledger, newest first, with what
  it observed and whether it counts now, side by side. A passed check that is
  *stale* passed then, about files or a configuration that changed since: it
  does not count now, and the check runs again at the next run. *Invalid*
  means its integrity cannot be confirmed; *unknown*, that what is needed to
  judge it is missing. Search by ID or check, filter by validity, result,
  kind, criterion or run; a record opens with its provenance (run, check,
  command, files, configuration, environment), the later records that
  invalidated it and its log.
- **Verification timeline**: the events about verification. An event that
  names a gate says *the gate then*: it describes that moment, not the
  decision of now.

**Export evidence** builds a ZIP of what was recorded. Choose **Summary**
(the default: records, decisions, references, validity, no logs) or
**Detailed** (also copies of the logs and test reports the evidence names,
from this task's folder only, cut to their last part, with values that look
like secrets masked; masking recognizes common shapes only, so share a
detailed bundle only with people you would show these logs to). The dialog
previews the files, the gate, what was left out and the size; the file is
built again when you download it, and success is said only once it arrived.
Neither mode includes the project's files.

Each bundle carries a `manifest.json` that lists every file with its SHA-256
and size. Check one anywhere PatchRondo is installed:

```bash
patchrondo bundle verify patchrondo-evidence-T-0123456789ab-summary.zip
patchrondo bundle verify bundle.zip --json
```

It answers `INTACT` (exit 0), `INCOMPLETE` (1: something listed is missing,
the export said what it left out, no gate evaluation is about the exported
evidence, or the task's criteria cannot be read), `MODIFIED` (2: a file
differs, a file every export writes such as the evidence ledger is not even
listed, a file does not have the shape an export gives it, or the records
contradict each other, including an evidence ledger that fails its own
check or lost records the task had seen, which `LEDGER_DAMAGED` and
`LEDGER_UNANCHORED` name), `MALFORMED` (3), `UNSUPPORTED` (4: another format
or schema version) or `UNVERIFIABLE` (5: too large, or unreadable). It reads
the archive in memory and extracts nothing. **Matching hashes are not a
signature:** they show that the files agree with the manifest and with each
other, not that PatchRondo produced them. A bundle of a task that keeps
changing while it is exported is refused rather than assembled from files
that were never on disk together; try again when its run pauses. The format is in [architecture section 19](../ARCHITECTURE.md#19-verification-center-and-evidence-bundles).

---

[Next · Execution Center](execution.md)
