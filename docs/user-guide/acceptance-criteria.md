[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Criteria and checks

Every acceptance criterion of a task is tracked on its own. PatchRondo works
out what each one needs, who in the task can do it and who can verify it, and
keeps the proof.

**Capabilities belong to whoever has them.** There are four executors: the
developer agent, the reviewer agent, PatchRondo itself and you. The developer
may have file tools and no shell; PatchRondo can still run the project's
tests, because that is its own capability. *Who can do what in this task*, on
the task page, lists them, each marked *Observed* (seen on this computer),
*Configured* (follows from a setting PatchRondo passes or enforces), *Not
available* or *Unknown*. Nothing is started to find out, and no model is
asked.

| A criterion about | Done by | Verified by |
|---|---|---|
| The code: logic, refactoring, documentation | The developer | The reviewer, reading the code |
| Tests that pass | PatchRondo, with the commands you allowed | The result of those commands |
| A build or a package | PatchRondo, when one of your commands does it; otherwise you | That command's result, or your check |
| Another program, a real device, something only a person can judge | You | Your check, with its evidence |
| A download, a commit, a pull request, a publication | You, after your explicit authorization | Your check, with its evidence |

The kind of each criterion is read from its text by fixed rules, in English
and Italian. When the rules cannot place one (a licence, the rules of a
platform), it is shown as *Unclear what it needs* with the reason, never as
done. You decide over the rules by starting a criterion with a tag:
`[manual]`, `[build]`, `[external]`, `[publishing]`, `[integration]`,
`[test]`, `[code]`, and `[optional]` for one the task may finish without. The
*New task* form shows this preflight while you type; it never stops a task
from being created.

**What a criterion can be:**

| Shown as | Meaning |
|---|---|
| *Not verified yet*, *In progress* | Waiting for the developer, the tests or the review |
| *Verified* | Evidence is on record and still counts |
| *Failed* | The reviewer asked for a change to the code, a command failed, or your check did not pass |
| *Blocked · something is missing* | No program or command in this workflow can do it; the row says which |
| *Needs your authorization* | An operation that is never done without your decision |
| *Needs a check by you* | Only a person can verify it |
| *Unclear what it needs* | It could not be classified; your evidence settles it |

**Code and task are judged apart.** *Code: Approved* means the review approved
it, the project's commands passed and there are changes. *Task as a whole*
says whether every required criterion is verified. With the code approved and
criteria open, the task pauses at *Validate*: it is not done, and it is not
sent back to a developer who can do nothing about it. Resuming it calls no
agent while nothing changed.

**The reviewer answers per criterion.** Besides its verdict, which is about
the code, it gives each criterion one outcome: satisfied, the code has to
change, a check is missing, nobody here has the tools, an operation has to be
authorized, a person has to act. PatchRondo validates that answer. A request
for changes that names no change to the code asks nothing of the developer,
so nothing goes back to the developer. Neither does a change to the code that
the reviewer asks for a criterion no change to the files can satisfy, such as
a check inside another program: that criterion waits for you. What the
reviewer says about a criterion it cannot verify is shown as its opinion and
is not evidence. A real defect in the code still goes back, with the outside
checks listed apart.
An issue the reviewer marks as a change the code requires keeps the code from
being approved, whatever its severity; an *observation* never does. For a task
created with its criteria, an approval has to give each criterion it verifies
an outcome of its own: one that leaves a criterion out is not accepted, the
task pauses with *unreadable review*, and Resume asks for the review again.

**Evidence, not statements.** A criterion is verified only by records of the
task's evidence ledger: a command PatchRondo ran (with its exit code, its log
and the fingerprint of the files it ran on), a review PatchRondo validated,
or a check you attached. What the developer writes in its handoff is never
evidence. Records are never edited; when the files change after a check, the
records about the earlier files stop counting and the criterion is open
again.

**What you can do on the page**, each without any agent being called:

- **Attach evidence** to a criterion a person may verify: what you did and
  saw, and where the proof is, or a file that PatchRondo fingerprints
  (SHA-256) itself. A statement alone is refused. A check that did not pass
  is sent to the developer at the next run.
- **Authorize or decline** the operation of a criterion. PatchRondo and the
  agents never download, commit or publish, with or without it: authorizing
  means that you take the operation on yourself, and the criterion then waits
  for its evidence.
- **Check again** after installing a program or changing the project's
  commands, and **Complete the task** when everything required is verified.

To let PatchRondo verify a build or a package, add the command to the
project's commands in *Settings → Tests*: it runs with the consent you already
gave there, and its result is the evidence.

A task created before criteria were tracked keeps working. If it ended, it is
shown as it was, with nothing said about each criterion; if it runs again,
its criteria are read from its description with nothing taken as verified.
A saved record of the criteria that this version cannot read, such as one
written by a later version or edited by hand, is never replaced: the task pauses with *the
saved criteria cannot be read* and calls no agent. Open it with the version
that saved it, or put back its `state.json`, and resume. The criteria shown
on the task page, in the list and by `patchrondo criteria` are judged against
the evidence ledger as it is when you look; a criterion saved as verified
whose evidence no longer counts says so. A ledger that no longer holds what
was saved, for example after a line was removed from it, counts for nothing
there until the next run or *Check again* starts it again.

---

[Next · Verification Center](verification.md)
