# PatchRondo

**Autonomous AI Development & Code Review**

Describe a task. Let AI agents build, review, and refine the solution.

![Task enters PatchRondo's autonomous development and review feedback loop, with tests and acceptance criteria, producing verified changes ready for integration.](docs/assets/patchrondo-workflow-v3.png)

[Quick start](#quick-start) · [Installation](#installation) · [User guide](docs/USAGE.md)

[![CI](https://github.com/luigiggigo/patchrondo/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/luigiggigo/patchrondo/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![Experimental alpha](https://img.shields.io/badge/Status-experimental%20alpha-F59E0B)](CHANGELOG.md)
[![MIT license](https://img.shields.io/badge/License-MIT-22C55E)](LICENSE)

PatchRondo coordinates Claude Code and OpenAI Codex CLI in a local development
and review loop. One agent implements a task in a dedicated Git worktree;
the other reviews the changes. PatchRondo runs the tests you authorize,
returns actionable feedback to the developer and saves progress for resumption.

The loop runs within configured limits and pauses for missing consent,
evidence or user decisions. Verified changes require passing configured tests,
code approval and evidence for every required acceptance criterion; you still
review and integrate them yourself.

Manage projects, follow agent activity and inspect changes from a local browser
dashboard or the command line. The Python runtime has no external dependencies;
the dashboard needs no build step.

PatchRondo is experimental software for trusted repositories. It uses the
official CLIs and their existing logins; agent calls consume your account's
quota and follow its billing configuration. This independent project is not
affiliated with Anthropic or OpenAI.

## How it works

1. **Define a task.** Select a project, assign the developer and reviewer,
   and describe the change and its acceptance criteria.
2. **Develop and test.** PatchRondo creates a dedicated branch and worktree,
   checks the environment, invokes the developer and runs authorized tests.
   Without test consent, it pauses before calling the reviewer.
3. **Review and refine.** The reviewer reads the changes. Feedback returns
   to the developer until the code is approved or a configured limit is reached.
4. **Verify and integrate.** Completion requires passing tests, code approval
   and evidence for every required acceptance criterion. Checks that need you
   pause the task. You review and integrate the result yourself.

Tasks retain checkpoints, logs, test results and review feedback. Quota errors
pause the loop; optional automatic recovery retries within configured limits
while the run process remains active.

Test results are what PatchRondo itself observed: it runs the configured
checks, reads a JUnit XML report where one is configured, and records each
result in the task's evidence ledger before any agent sees it. A developer's
"all tests pass" is never one of them
([checks with a report](docs/USAGE.md#checks-with-a-report)).

<details>
<summary>Technical view: contracts, decisions, evidence and recovery</summary>

![Task Contract supplies criteria and a plan to orchestration. The verification runner and evidence ledger supply current evidence to its decisions. Quota recovery resumes from a saved plan only when enabled and due. Completion requires code approval and every required criterion verified.](docs/assets/patchrondo-records.svg)

This view maps the current [runtime modules](docs/ARCHITECTURE.md#1-components):
`core.py` and `acceptance.py` make the orchestration decisions;
`verification.py` runs configured checks, `evidence.py` keeps their records,
and `provenance.py` says which of them still apply to the task as it is;
`gate.py` decides whether the task may be completed;
`recovery.py` handles opt-in, bounded quota retries. Missing evidence or a
required external check keeps the task open. The broader 0.35 Evidence Engine
remains a separate [roadmap proposal](docs/ROADMAP.md).

</details>

## Development toward 0.3

Phase 1 of the [0.3 roadmap](docs/ROADMAP.md) is functionally implemented:
the **Task Contract** keeps versioned acceptance criteria; **Review Findings**
keep RF identities across iterations; **Workflow History** records WE events
and their references; the **Evidence Ledger** determines which intact records
verify criteria. Code approval and completion of every required criterion are
separate. Findings and history do not themselves prove success.

The package metadata remains **0.2.1**. **0.3.0 is in development**; this is
experimental software, with no stable release established. The next phase,
Progress & Stagnation Detection, has its first parts in the source for tasks
that opt into adaptive execution: progress signals and a stagnation policy
(Phase 2.5, Steps 11-12), and an **Execution** tab that shows each recorded
task's agent calls, budgets, progress and pause, with the project's execution
settings in Settings (Steps 13-14; see the [roadmap](docs/ROADMAP.md)). A task
whose saved count of iterations without progress is missing or does not match
its other records pauses before any agent call instead of counting from zero
(Step 15A), and so does a recorded task whose execution record is missing,
instead of running without its budget (Step 15B.1). On native Windows the
dashboard's Stop asks the run to end its agent and everything that agent
started, and shows the stop as done only once that is confirmed (Step 15B.2).
`--unlock` releases a lock left by a lost run there too, once the run and
every process it recorded are shown gone, and a run that is ending is shown
as such, not as starting (Step 15B.3).
The separate 0.35 Evidence Engine proposal already has a verification runner,
provenance and invalidation, the acceptance gate, and a **Verification Center** with **evidence bundles** in
the source; it is not that next phase. The Verification tab of a task says
what was verified, what still counts, why the task is not complete and what
unblocks it; *Export evidence* writes a ZIP whose manifest
`patchrondo bundle verify` checks (integrity, not a signature). See the [record boundaries](docs/ARCHITECTURE.md#03-record-boundaries)
and [validation record](docs/REVIEW.md) for evidence and remaining limits.
CI results are recorded per commit: the failed history import in `15750e6`
is corrected in `753d957`; its newer run has its own status in that record.
The run of `533ba8a` (October 18, 2026), the first with the test suite in
shards, failed with three errors in Ubuntu and macOS jobs from a race of the
test fixtures with Git's background maintenance, whose correction that record
describes; its Windows shards passed. The run of `eb295cc`, which publishes
that correction, failed one test with Python 3.11 on macOS: a timeout read as
a refused start, a defect of the runtime that the same record explains. The
run of `b962214`, which corrects it, passed in every job. The run of
`abfb476` (November 4, 2026) failed one test of the fingerprint with Python
3.13 on Ubuntu and macOS, a defect of the test that the record also explains.
The run of `a0bc8b5`, which corrects it with the acceptance gate, passed in
every job, and so did the runs of `268b82d`, `73858c1`, `8e548b0`,
`1eb8056`, `fa3e615` and `b429da0` (November 7, 2026).

## Requirements

- Python **3.11+** and Git.
- Claude Code 2.1.248+ with `--restricted` support and Codex CLI, installed
  on `PATH` and authenticated before running tasks.
- A trusted Git repository with a clean working tree and at least one commit.

Linux and macOS are supported. On Windows, **WSL2 is recommended** for process
cleanup and interruption handling; native Windows has limitations described
in the [user guide](docs/USAGE.md#security-and-practical-limitations).

## Quick start

From Linux, macOS, WSL2 or Git Bash:

```bash
git clone https://github.com/luigiggigo/patchrondo.git
cd patchrondo
./init.sh
./main.sh
```

`init.sh` creates a virtual environment, installs the package and checks CLI
availability without calling a model. `main.sh` opens the dashboard.

The setup wizard lets you register a repository, check the agents, choose
roles and configure test consent. Then describe a task on the home page and
press **Start task**. Starting or resuming a task calls the real agents.

To explore the dashboard with sample data:

```bash
./main.sh --demo
```

The demo starts with tests disabled. Starting a task from the demo still
uses the real provider CLIs.

### Installation

Alternatively, install from the cloned checkout in your own Python environment
(on native Windows, use PowerShell):

```bash
python -m pip install -e .
patchrondo
```

For terminal workflows, start with `patchrondo --help` and the
[command-line guide](docs/USAGE.md#command-line).

## Safety and limitations

- **Tests require explicit consent.** Configure commands and acknowledge that
  you trust the repository. Tests run on your computer with your permissions;
  a Git worktree does not sandbox them.
- **The reviewer is read-only.** Developer settings that broaden access
  require a separate acknowledgement.
- **Results need human review.** AI approval is not a guarantee of correctness.
  PatchRondo does not automatically commit, merge, push or publish changes.
- **Task data is private.** State, logs and transcripts live outside the target
  repository, under `~/.patchrondo` by default. Keep them and the dashboard's
  session link private. The server listens on `127.0.0.1` only.

Read [SECURITY.md](SECURITY.md) before running tasks, including the limitations
of provider sandboxes, credential filtering and billing settings.

## Documentation

| Guide | Contents |
|---|---|
| [User guide](docs/USAGE.md) | Dashboard, CLI, agent settings, acceptance criteria, recovery and integration |
| [Contributing](CONTRIBUTING.md) | Development setup and contribution guidelines |
| [Testing](docs/TESTING.md) | Simulated checks, browser tests and opt-in real-provider validation |
| [Architecture](docs/ARCHITECTURE.md) | Engine, state, permissions and module responsibilities |
| [Interface design](docs/DESIGN.md) | Dashboard layout, components and accessibility |
| [Changelog](CHANGELOG.md) | Version history and dated changes |
| [Validation record](docs/REVIEW.md) | Dated results, platforms and known verification gaps |
| [Roadmap](docs/ROADMAP.md) | 0.3 phases, release requirements and separate proposals |

Licensed under the [MIT License](LICENSE).
