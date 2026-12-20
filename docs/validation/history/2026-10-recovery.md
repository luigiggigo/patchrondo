[Index](../../REVIEW.md) · [Status](../../STATUS.md)

> Historical validation. Each result applies only to its recorded scope. See [provider restrictions](../../STATUS.md) before interpreting earlier runs.

## Automatic quota recovery (October 10, 2026)

Added opt-in recovery after provider usage limits: the `recovery` configuration
section, `--auto-resume` / `--no-auto-resume`, reset parsing in `providers.py`,
the policy and foreground supervisor in the new `recovery.py`, and the plan in
`state.json`, reports and the dashboard. It is disabled by default. This
supersedes the statement in the previous section that the runtime never retries
a quota failure: it still does not unless recovery is active. The validation
recorded first was local. The maintainer then committed and pushed that state
to `main` as `791566c`, and
[GitHub CI run 38065224479](https://github.com/luigiggigo/patchrondo/actions/runs/38065224479)
completed successfully for it: all six jobs, Python 3.11 and 3.13 on
`ubuntu-latest`, `windows-latest` and `macos-latest` (read with `gh` on October
10, 2026). No version was tagged or released. The follow-ups described further
down were not part of that run; each states its own status. **No provider calls
were made**:
every check below used scripted or synthetic providers.

Design points reviewed:

- The retry plan is saved in the same atomic write as the quota pause, while
  the task lock is held. `run_task` evaluates a pending plan before it clears
  `last_error`, and makes no provider call before `resume_at`.
- The supervisor waits without the lock. On waking it passes the `resume_at` it
  waited for; `run_task` rereads the state under the lock and proceeds only if
  that plan is still saved, still a quota pause and due.
- Only `quota` is retried. Retries are bounded by consecutive failures without
  progress and by a total wait budget; a known reset beyond the budget leaves
  the task paused. A stated reset cannot shorten the backoff.
- Locks are never removed automatically, and `--unlock` is not passed to
  automatic retries. A lock found at retry time ends recovery with an error.
- From provider output, recovery adds to task state the failure kind, the
  provider name and a parsed reset. `last_error.message` also holds an excerpt
  of that output, as it did before this change (corrected wording; see the
  second follow-up below).

Validation, all on October 10, 2026:

- The suite grew from 82 to **140 tests**: 56 in `tests/test_recovery.py` and
  two more driver tests. Native Windows with Python 3.13.3: 137 passed, 3 POSIX
  tests skipped. Native Windows with Python 3.11.3: 137 passed, 3 skipped. WSL2
  (Linux 6.6.87.2-microsoft-standard-WSL2) with Python 3.12.3: 140 passed. The
  recovery tests use an injected clock and replace `providers.execute` with a
  guard that fails the test if a provider CLI would be started.
- They cover the default-off and legacy configurations, strict setting types
  and ranges, reset parsing (explicit offset, relative waits, ambiguous,
  impossible and expired times), a misclassified error, the retry limit, the
  wait budget, a reset beyond the budget, restart before the reset, absence of
  the lock during every wait, two supervisors (threads, one inside its provider
  call), counter reset on progress, review resumed without repeating
  development or tests, Ctrl+C while waiting, an orphaned lock with `--unlock`
  given to the first run, the conservative native-Windows liveness check, each
  non-quota failure kind, reports, events and the CLI flags.
- Protection check: 26 single changes that each remove one safeguard (for
  example the due check under the lock, the plan comparison, the retry limit,
  the budget, the safety margin, lock-free waiting, strict integer types, the
  explicit-offset requirement) were applied one at a time to the sources and
  the recovery tests rerun. 25 made tests fail. The one that did not, accepting
  an expired reset, exposed a missing assertion; with that test added it fails
  too. This is a manual, local check, not part of the suite.
- `python tools/reliability_e2e.py --repeat 3`, now seven scenarios in both
  pairings. WSL2: **42 passed, 0 failed, 0 skipped**, exit status 0 (report in
  the ignored `.test-tmp/reliability-recovery-wsl.json`). Native Windows with
  Python 3.13.3: 30 passed, 0 failed, 12 skipped (the POSIX interruption and
  crash scenarios), exit status 0. In the new `auto-resume` scenario one runner
  started with `--auto-resume` meets `Retry after 300 seconds` from the
  synthetic reviewer, waits on a virtual clock and completes: three provider
  calls, one development and one test run, no lock during the wait, and the
  retry not before the planned time. A negative control with a reviewer that
  never leaves its limit ends after five calls with recovery stopped.
- That scenario found a defect during development: the stated reset was saved
  with its fractional second truncated, so a retry could start up to one second
  before "reset plus margin". Times a retry depends on are now rounded up. A
  regression test with a sub-second clock fails against the truncating code
  and passes with the fix.
- One real-clock check under WSL2, with synthetic CLIs and a 12-second stated
  reset: SIGINT during the wait ended the runner with status 2, plan and pause
  unchanged and no lock; a restarted runner made exactly one more call, 0.04 s
  after the planned time, and completed. 10 of 10 checks passed. This was an
  ad-hoc script and is not in the repository.
- The dashboard task page and overview were rendered in headless Chrome from
  the demo data, which now includes a paused task with a saved plan. The demo
  makes no provider calls; the throwaway directory was removed afterwards.
- Packages built from this tree passed `twine check`; the wheel contains
  `patchrondo/recovery.py`. Publication scanner: exit status **1** with the same
  four findings as before (ignored `debug.log` and the three binary images).
  This is not a clean scan. Changed text files were checked for UTF-8 and LF.

Follow-up on the same day, from a review of the change: `OfficialCLI.invoke`
classified `stderr or stdout`, so when both streams had content only standard
error was read. A usage limit printed on standard output next to a generic
error on standard error became `agent_error`, and a reset time on the other
stream was lost. Both streams are now read. Standard error decides the kind
when it names a specific cause, so agent text on standard output cannot turn
a login failure into a usage limit; otherwise standard output decides. A reset
stated on either stream is kept, also when Claude exits with status 0 and
reports the failure in its JSON result. The saved diagnostic shows a bounded
excerpt of each stream.

- Three adapter tests were added. Against the previous code five of their
  cases failed: a usage limit only on standard output for each provider, a
  reset only on standard output, a reset on standard error beside an
  `is_error` result, and a usage limit on standard output behind a long
  standard error. A further case checks that a login failure on standard
  error is not reclassified by standard output.
- Reading standard output widens what can match the usage-limit patterns when
  standard error is empty or generic. The retry limit remains the bound.
- The protection check and the real-clock check described above were ad-hoc
  scripts. They are now `tools/recovery_checks.py`, with two tests of their
  own. `protections` works on a temporary copy of the sources, so the working
  tree is not modified, and covers 32 safeguards: the original 26, the two
  rounding fixes and four for the stream handling.

Every check was then rerun on the final code of this follow-up, still on
October 10, 2026 and without provider calls:

- Suite: **145 tests**. Native Windows with Python 3.13.3: 142 passed, 3 POSIX
  tests skipped. Native Windows with Python 3.11.3: 142 passed, 3 skipped. WSL2
  (Linux 6.6.87.2-microsoft-standard-WSL2) with Python 3.12.3: 145 passed.
- `python tools/recovery_checks.py protections` on native Windows with Python
  3.13.3: 32 of 32 removed safeguards detected, exit status 0.
- `python3 tools/recovery_checks.py real-clock` under WSL2: 10 of 10 checks
  passed, the retry 0.04 s after the planned time, exit status 0. On native
  Windows it reports itself skipped.
- `python tools/reliability_e2e.py --repeat 3`: WSL2 42 passed, 0 failed, 0
  skipped; native Windows 30 passed, 0 failed, 12 skipped; exit status 0.
- Packages built outside the repository's `dist/` passed `twine check`. The
  wheel contains `patchrondo/recovery.py`; the source archive contains
  `tools/recovery_checks.py` and no `AGENTS.md`.
- Publication scanner: exit status **1**, 53 files checked, the same four
  findings (ignored `debug.log` and the three binary images). Not a clean scan.

Documentation was updated after these runs and checked for links, UTF-8 and LF.
The maintainer committed and pushed this follow-up as `f4f8ad0`;
[GitHub CI run 38068523374](https://github.com/luigiggigo/patchrondo/actions/runs/38068523374)
completed successfully for it, all six jobs (read with `gh` on October 10, 2026).

Second follow-up on the same day, from a further review. Two points were
checked against the code and both were present:

- A reset stated only as a wait was ignored. `AgentFailure` allows an adapter
  to set `retry_after_seconds` without `retry_at`; the value was saved but the
  retry decision read `retry_at` alone, and a non-integer wait was dropped
  silently. The official adapter always sets both, so its behavior was not
  affected. `recovery.stated_reset` now accepts either form: a wait counts
  from the failure time, the later instant is used when both are given, and
  `last_error` always saves the result as `retry_at`, rounded up. A saved pause
  that holds only the wait is honored as well. Zero, negative, non-numeric and
  non-finite waits are not used; a wait beyond any date stops recovery instead
  of being brought forward.
- Documentation said that only structured metadata is kept from provider
  output. `last_error.message` also holds the adapter's diagnostic, an excerpt
  of that output, as it did before recovery existed. `SECURITY.md`,
  `ARCHITECTURE.md`, the docstrings and the design point above now say so. On
  one path the excerpt was not bounded: a Claude `is_error` result was saved
  whole. It is now limited to about 1,200 characters like a failed exit.

Six tests were added; nine of their cases failed against the previous code.
The protection check gained three entries for the wait-only form. Every check
was rerun on this code on October 10, 2026, without provider calls:

- Suite: **151 tests**. Native Windows with Python 3.13.3: 148 passed, 3 POSIX
  tests skipped. Native Windows with Python 3.11.3: 148 passed, 3 skipped. WSL2
  (Linux 6.6.87.2-microsoft-standard-WSL2) with Python 3.12.3: 151 passed.
- `python tools/recovery_checks.py protections` on native Windows with Python
  3.13.3: 35 of 35 removed safeguards detected, exit status 0.
- `python3 tools/recovery_checks.py real-clock` under WSL2: 10 of 10 checks
  passed, the retry 0.05 s after the planned time, exit status 0; skipped on
  native Windows.
- `python tools/reliability_e2e.py --repeat 3`: WSL2 42 passed, 0 failed, 0
  skipped; native Windows 30 passed, 0 failed, 12 skipped; exit status 0.
- Packages built outside the repository's `dist/` passed `twine check`.
  Publication scanner: exit status **1**, 53 files checked, the same four
  findings. Not a clean scan.

Diagnostic excerpts and run logs are not filtered for secrets; that is
unchanged and documented, not fixed. The maintainer committed and pushed this
second follow-up as `375d0cd`;
[GitHub CI run 38071152945](https://github.com/luigiggigo/patchrondo/actions/runs/38071152945)
completed successfully for it, all six jobs (read with `gh` on October 10, 2026).

Third follow-up on the same day, from a further review with three points.

- *Classification precedence.* Confirmed: quota patterns were tested before
  authentication patterns, so one message naming both became `quota` and could
  be retried. The rules are now an ordered list with authentication first.
  Three mixed messages, each on either stream and as a Claude `is_error`
  result, failed against the previous code. The rule that a specific cause on
  standard error is not overridden by standard output is unchanged and now
  tested in both directions.
- *Real messages.* No usage limit was provoked and no provider call was made,
  so nothing was observed live. Two offline sources were read instead.
  The public Codex source at tag `rust-v0.160.1`, the installed version
  (`codex-rs/protocol/src/error.rs`, `format_retry_timestamp`), shows that a
  usage limit reads "You've hit your usage limit. … or try again at 3:45 PM."
  when the reset falls on the same local day and "… try again at Oct 12th,
  2026 3:45 PM." otherwise, in the local time zone of the Codex process, with
  no zone and no seconds; without a reset it ends "try again later." The
  parser recognized none of these, so every real Codex limit would have used
  the backoff only. For Codex failures this form is now read in the local
  zone of the host, rounded up one minute, taking the later instant in an
  hour repeated by a clock change; the same text from another source is still
  not used. The strings of the installed Claude Code 2.1.295 binary were
  searched as well. They contain fragments such as "You've hit your" and
  "resets at" and an internal reset in epoch seconds, but the text printed in
  non-interactive mode could not be established, so nothing was added for
  Claude Code: its limits are expected to fall back to the backoff.
- *Native Windows locks.* Not changed. A liveness check alone would not make
  unlocking safe there, because a timeout terminates only the direct child and
  surviving descendants of an agent are not recorded. It is listed in the
  README roadmap together with process-tree tracking.

Five tests were added (one skipped without POSIX `tzset`), and four entries in
the protection check. Every check was rerun on this code on October 10, 2026,
without provider calls:

- Suite: **156 tests**. Native Windows with Python 3.13.3: 152 passed, 4
  skipped (3 POSIX process tests and the time-zone test). Native Windows with
  Python 3.11.3: 152 passed, 4 skipped. WSL2 (Linux
  6.6.87.2-microsoft-standard-WSL2) with Python 3.12.3: 156 passed. The
  recovery tests also passed under WSL2 with `TZ` set to `Asia/Tokyo`,
  `America/Los_Angeles` and `Pacific/Kiritimati`; the Windows runs used the
  host's own zone.
- `python tools/recovery_checks.py protections` on native Windows with Python
  3.13.3: 39 of 39 removed safeguards detected, exit status 0.
- `python3 tools/recovery_checks.py real-clock` under WSL2: 10 of 10 checks
  passed, the retry 0.04 s after the planned time, exit status 0; skipped on
  native Windows.
- `python tools/reliability_e2e.py --repeat 3`: WSL2 42 passed, 0 failed, 0
  skipped; native Windows 30 passed, 0 failed, 12 skipped; exit status 0.
- Packages built outside the repository's `dist/` passed `twine check`.
  Publication scanner: exit status **1**, 53 files checked, the same four
  findings. Not a clean scan.

The checks above were recorded locally before this follow-up was pushed.
It is now included in the published source; see the current status above.

Not verified:

- Recovery with authenticated CLIs. No real usage-limit failure was observed.
  The Codex wording comes from its source, not from the output of `codex exec`
  at a limit: which stream carries it and what surrounds it are unconfirmed.
  The Claude Code wording is unknown. An unrelated error may still be
  classified as a usage limit (the retry limit applies).
- Waits of realistic length, system suspend during a wait and clock changes
  during a wait. Named time zones in messages are not read.
- A supervisor started from the dashboard, beyond the unchanged run-start path;
  dashboard Run/Resume was not exercised because it invokes real provider CLIs.
- The third follow-up on macOS or on Linux outside WSL2. The CI runs named
  above cover those platforms for commits `791566c`, `f4f8ad0` and `375d0cd`
  only.
- Two supervisors as separate operating-system processes; concurrency was
  tested with threads sharing the same lock file and state.

---

[Next · PatchRondo 0.2: interface, projects and process truth (October 10, 2026)](2026-10-dashboard.md)
