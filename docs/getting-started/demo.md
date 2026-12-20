[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Try it with sample data

`./main.sh --demo` (or `python tools/demo_dashboard.py` from a source checkout)
creates two throwaway repositories with sample tasks and opens the interface
with tests disabled. The samples are saved states with no process behind them,
and the interface presents them that way. The demo deletes its files only
after a normal exit confirms there are no active runs, pending starts or run
locks. It keeps them after an uncertain or interrupted shutdown, or with
`--keep`, and prints their location. A second Ctrl+C during shutdown keeps the
files and exits with code 130.

Stopping the interface refuses new runs and waits up to 30 seconds for run
starts already in progress. Active runs continue in their separate processes;
their output is saved as `ui-run.log` in the task directory. Idle connections
do not delay shutdown.

---

[Next · Command line](../reference/cli.md)
