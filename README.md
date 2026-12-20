# PatchRondo

**A local dashboard for code changes, review and evidence.**

PatchRondo keeps each task in a dedicated Git worktree. You can see what changed, which checks ran and why a task still needs attention. You decide what to integrate.

> **Real model calls are blocked.** This source refuses Claude Code and Codex calls while external tool isolation remains unverified. Login, test consent and a successful sandbox probe cannot clear this restriction. You can explore sample tasks, prepare work and inspect saved evidence. [Operational status](docs/STATUS.md) · [Security](SECURITY.md)

[Try the demo](#quick-start) · [First task](docs/getting-started/first-task.md) · [Documentation](docs/README.md) · [Troubleshooting](docs/troubleshooting/common-problems.md)

## Quick start

From a terminal with Python 3.11+ and Git, try the dashboard with temporary sample projects. No provider account is needed to explore them.

```bash
git clone https://github.com/luigiggigo/patchrondo.git
cd patchrondo
python tools/demo_dashboard.py
```

Open **Tasks**, select a sample and compare the review with the test results. Keep the session link private. Stop the server with Ctrl+C. See [demo cleanup](docs/getting-started/demo.md).

![Dashboard with the task composer, project selector and role settings](docs/assets/dashboard.png)

*Screenshots use scripted providers. The Ready indicators belong to the test fixture.*

## Installation

In an activated virtual environment in the checkout, run

```bash
python -m pip install -e .
patchrondo
```

[Platform instructions](docs/getting-started/installation.md) · [CLI reference](docs/reference/cli.md)

## Requirements

| Platform | What to know |
| --- | --- |
| Linux and macOS | Python 3.11+, Git and a browser. Process cleanup uses POSIX groups. |
| Windows with WSL2 | Recommended for orchestration. Use Git and Python in the same Linux environment. |
| Native Windows | Use PowerShell. Job supervision depends on the type of call. See [Windows diagnostics](docs/troubleshooting/windows.md). |

Use trusted repositories. Tests run with your permissions after explicit consent. The runtime has no third-party Python dependencies and the dashboard needs no build step.

## How it works

1. **Describe a change.** For example, ask for a CSV export with one header row and a test for empty input.
2. **Define success.** Separate the automated checks from anything you need to inspect yourself.
3. **Inspect the review.** In the simulated loop, one agent implements and another reviews. A required change can start another iteration within the budget.
4. **Verify and integrate.** The gate checks current evidence and code approval. Inspect the diff and integrate manually.

![Verification Center with code approved and one required external check outstanding](docs/assets/verification.png)

*Approval alone leaves this example open. AC-02 still needs evidence.*

<details>
<summary>Why a task can pause even when a provider is available</summary>

![Execution Center showing a refused next call because its step budget is exhausted](docs/assets/execution.png)

The task retains its original limits. See [execution budgets](docs/user-guide/adaptive-execution.md) and [pause reasons](docs/reference/pause-reasons.md).

</details>

## Safety and limitations

Keep private state and logs outside the repository. A worktree shares host privileges. The dashboard listens on loopback and uses a private session token. Review the [security model](SECURITY.md) before registering a project.

## Development toward 0.3

PatchRondo is experimental. See [current capabilities](docs/STATUS.md), [roadmap](docs/ROADMAP.md) and [dated validation](docs/REVIEW.md).

## Documentation

[User guide](docs/USAGE.md) · [Architecture](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Testing](docs/TESTING.md) · [Changelog](CHANGELOG.md)

Independent project, unaffiliated with Anthropic or OpenAI. [MIT license](LICENSE).
