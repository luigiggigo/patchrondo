# Interpreting validation

Start with the [provider assessment](provider-validation.md) and [known limitations](known-limitations.md). A simulated pass covers orchestration. A real-provider observation covers the tested configuration at that time. A CI run covers its own revision.

## December 20, 2026 · Run ledger, a second review

A second review found that the third correction below was not complete. The
Execution tab, its API and the *Execution* section of the report still read
a count of zero tokens saved by an earlier version as *0 tokens*, while
*Runs* said unknown. They now say unknown too, except for a call that started
no process. The new test failed on the sources from before this change. All
agents were scripted. No model was asked, no login was sent and no quota was
used.

| Check | Platform | Result |
| --- | --- | --- |
| Whole test suite | WSL2, Python 3.12.3 | 1,725 tests: 1,684 passed, 41 skipped |
| Execution report tests | Windows 11, Python 3.13.3 and 3.11.3 | 44 passed on each |
| Execution Center tests | Windows 11, Python 3.13.3 | 15 passed |
| The ten modules `tests/test_r*.py`, among them `test_recovery_checks.py` and `test_reconciliation.py` | Windows 11, Python 3.13.3 | 232 tests: 228 passed, 4 skipped |
| Reliability scenarios, 3 repetitions | WSL2 | 42 passed |
| Reliability scenarios, 3 repetitions | Windows 11 | 30 passed, 12 skipped (they need POSIX signals) |
| Recovery with the real clock | WSL2 | 10 of 10 |
| Removed safeguards noticed by the tests | WSL2 | 725 of 725 |
| Execution scenario of the dashboard in the browser | Windows 11 | 66 of 66 |

The whole suite did not run on Windows this time.

## December 20, 2026 · Run ledger, corrections after a review

A review of the run ledger found four defects, all confirmed and corrected:
calls counted before their process existed, a retry missed when the supervisor
was started again, Codex's zeros taken for a token count, and a cost no float
can hold that raised an error. [Workflow history](../architecture/history.md#runs-and-what-their-calls-used)
has the rules. All agents were scripted. No model was asked, no login was sent
and no quota was used.

| Check | Platform | Result |
| --- | --- | --- |
| Whole test suite | WSL2, Python 3.12.3 | 1,724 tests: 1,683 passed, 41 skipped |
| Whole test suite | Windows 11, Python 3.13.3 | 1,724 tests: 1,693 passed, 30 skipped, 1 failed (below) |
| New tests on the sources from before the corrections | Windows 11, Python 3.13.3 | Failed, as they must |
| Reliability scenarios, 3 repetitions | WSL2 | 42 passed |
| Reliability scenarios, 3 repetitions | Windows 11 | 30 passed, 12 skipped (they need POSIX signals) |
| Coherence of the records at every checkpoint | WSL2 and Windows 11 | 9 passed on each |
| Recovery with the real clock | WSL2 | 10 of 10 |
| Removed safeguards noticed by the tests | WSL2 | 722 of 723, then corrected (below) |
| Dashboard in the browser | Windows 11 | 508 of 508 |

The failure was `test_unsafe_names_duplicates_and_links_are_refused_and_nothing_is_written`.
It compares the whole temporary folder, where another process had just made a
folder. The file passed alone with a temporary folder of its own (61 tests).

The safeguard no test noticed rejected a cost of zero, which a second check had
come to reject too. One check is left for both a zero and what rounds to one,
so there are 722. After that change the whole suite ran again on WSL2, with
the 82 protections of the four modules it could reach, all noticed. The
other rows were not repeated: the check accepts and refuses the same costs.

That Codex writes zeros when it received no count was read in its source, at
versions 0.160.1 and 0.161.0. It has not been observed in a real call.

## December 20, 2026 · Run ledger

Phase 3, Steps 03 and 04: [what the history says of each run](../architecture/history.md#runs-and-what-their-calls-used).
All agents were scripted. No model was asked, no login was sent and no quota
was used.

| Check | Platform | Result |
| --- | --- | --- |
| Whole test suite | WSL2, Python 3.12.3 | 1,712 tests: 1,671 passed, 41 skipped |
| Whole test suite | Windows 11, Python 3.13.3 | 1,712 tests: 1,681 passed, 30 skipped, 1 failed (below) |
| Reliability scenarios, 3 repetitions | WSL2 | 42 passed |
| Reliability scenarios, 3 repetitions | Windows 11 | 30 passed, 12 skipped (they need POSIX signals) |
| Coherence of the records at every checkpoint | WSL2 and Windows 11 | 9 passed on each |
| Recovery with the real clock | WSL2 | 10 of 10 |
| Removed safeguards noticed by the tests | WSL2 | 709 of 709 |
| Dashboard in the browser | Windows 11 | 507 of 507 |
| Filesystem sandbox of Codex CLI 0.161.0 | Windows 11, Python 3.13.3 and 3.11.3 | 6 passed on each |

The failure was `test_the_task_ends_exactly_as_without_live_activity`. It
compares the report of a task run with and without live activity. The new
*Runs* section names the model the CLI reported, which only the stream gives.
The comparison now leaves out the model and the tokens of that section and
still covers everything else. The test files changed after that run were run
again on Windows, with Python 3.13.3 and 3.11.3, and passed.

The shape of Claude's usage and cost comes from result lines saved on November
26, 2026 (claude 2.1.295) and from Anthropic's documentation. Their amounts in
a real call made through these sources have not been observed.

## December 20, 2026 · Offered tools, development sandbox and turns

Working sources on top of `29e12f3`. Windows 11 with claude 2.1.295 and
codex-cli 0.161.0; WSL2 with claude 2.1.302 and codex-cli 0.160.1. No model
was asked, no login was sent and no quota was used. Nothing here admits a
real call.

**Tools each command offers** (`tools/provider_inventory.py --own-home`, exit 0
on both systems). The tool starts the real command of each role against an
endpoint on this computer, with planted servers and hooks.

| Measured | Windows | WSL2 |
| --- | --- | --- |
| Control run without the restrictions | All planted Claude servers and hooks started, and the planted Codex servers | Same |
| Claude developer | Edit, Glob, Grep, Read, Write; nothing planted started | Same |
| Claude reviewer | Glob, Grep, Read, StructuredOutput; nothing planted started | Same |
| Codex developer and reviewer | Shell, patch, image, wait, clock and question tools of the CLI; no server, connector, plugin, web search or delegation | Same |
| Codex reviewer with each of the 8 visible models of the catalog | Nothing beyond the list above | Same |
| Codex with the user's own home | Nothing beyond the list above; the hosts it tried were refused by the local proxy | Same |

Before the correction, `--ignore-user-config` alone left resource tools of
installed plugins, web search and goals on offer under the user's own home.
Models that use the newer delegation tools also kept them with
`multi_agent` off. `agents.enabled=false` removed them.

**Development sandbox on Windows.** `tests/test_sandbox_real.py` with
`PATCHRONDO_REAL_SANDBOX=1` passed 6 of 6 on Python 3.13.3 and on 3.11.3.
With the access lists that Python 3.13 gives a new state folder, the
developer's sandbox could not change the worktree. After the confirmed change
it could. The reviewer's sandbox still could not, and the worktree of another
task stayed out of reach.

**Turns.** The count uses the response IDs of recorded and scripted streams.
No new real stream was made, so the count of a real call that reaches its limit
is not confirmed.

**Suites.** The counts of the test suite, the reliability scenarios, the
recovery checks and the browser check of the same sources are in the
[baseline of the Phase 3 audit](../phase3/audit.md#9-baseline).

Not run: any call to a real model, for any role or platform. The
[inventory](../TESTING.md#which-tools-a-command-offers-no-model) lists tools on
offer. It does not show what a model does with them, nor what an account, a
managed policy or another version adds.

## December 20, 2026 · Isolation and documentation checks

The working sources for the isolation change in `18c7585` were exercised with scripted providers. The targeted 385-test selection covered isolation, activity, agents, attempts, environment, live activity, native resume, sessions, supervision, verification and lock recovery. On Windows with Python 3.13, 9 were skipped. On WSL2 with Python 3.12, 13 were skipped. Both commands exited 0. Some subprocess tests emitted resource warnings. The separate recovery-check, process, dashboard Stop and coherence selection ran 73 tests on each platform with 6 skips each and exit 0.

The Windows browser suite reported 505 passing checks with scripted providers. The Windows filesystem sandbox tests passed five checks each on Python 3.11 and 3.13 with Codex CLI 0.161.0. These fixtures isolate the filesystem check. They make no model call and do not establish effective external tool isolation.

For the documentation screenshots, `tools/ui_e2e.py` captured the Start, Execution and Verification scenarios in headless Chrome. The Verification capture substitutes a readable example title for the security fixture title. The original security assertion runs separately in the full browser suite.

The [dated index](../REVIEW.md) preserves individual findings, failed checks and corrections. Match the revision, operating system and Python version before applying an observation. See [testing](../TESTING.md) for reproduction procedures.
