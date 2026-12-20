# Interpreting validation

Start with the [provider assessment](provider-validation.md) and [known limitations](known-limitations.md). A simulated pass covers orchestration. A real-provider observation covers the tested configuration at that time. A CI run covers its own revision.

## December 20, 2026 · Isolation and documentation checks

The working sources for the isolation change in `18c7585` were exercised with scripted providers. The targeted 385-test selection covered isolation, activity, agents, attempts, environment, live activity, native resume, sessions, supervision, verification and lock recovery. On Windows with Python 3.13, 9 were skipped. On WSL2 with Python 3.12, 13 were skipped. Both commands exited 0. Some subprocess tests emitted resource warnings. The separate recovery-check, process, dashboard Stop and coherence selection ran 73 tests on each platform with 6 skips each and exit 0.

The Windows browser suite reported 505 passing checks with scripted providers. The Windows filesystem sandbox tests passed five checks each on Python 3.11 and 3.13 with Codex CLI 0.161.0. These fixtures isolate the filesystem check. They make no model call and do not establish effective external tool isolation.

For the documentation screenshots, `tools/ui_e2e.py` captured the Start, Execution and Verification scenarios in headless Chrome. The Verification capture substitutes a readable example title for the security fixture title. The original security assertion runs separately in the full browser suite.

The [dated index](../REVIEW.md) preserves individual findings, failed checks and corrections. Match the revision, operating system and Python version before applying an observation. See [testing](../TESTING.md) for reproduction procedures.
