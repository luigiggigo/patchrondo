# Operational status

Source reviewed December 20, 2026. Package metadata: **0.2.1**. The 0.3 milestone describes development work. See the [roadmap](ROADMAP.md) for the separate 0.35 proposal.

**Real model calls are blocked** with `capability_isolation_unverified`. Both live preflight and the adapter refuse them. A filesystem sandbox check cannot establish which integrations an authenticated process can access. There is no supported user override. Without a model, the commands of both CLIs were shown to offer no integration, connector or delegation on December 20, 2026 ([record](validation/README.md#december-20-2026--offered-tools-development-sandbox-and-turns)). An authorized validation with a login has not followed.

| Capability | What you can do in this source | Basis |
| --- | --- | --- |
| Dashboard | Browse sample projects and inspect saved tasks | [Demo](getting-started/demo.md) |
| Task contract | Create a task and inspect its criteria without starting a run | [CLI](reference/cli.md) |
| Verification | Inspect current evidence and verify an existing ZIP offline | [Gate](architecture/acceptance-gate.md) and [bundles](architecture/bundles.md) |
| Adaptive execution | Inspect recorded budgets, attempts and progress. Continuations are exercised with scripted providers. | [Execution](user-guide/execution.md) |
| Live development, review, test drafting and model tests | Blocked for both providers, including after confirmation | [Containment assessment, November 26](validation/provider-validation.md) |
| Native session resume | No validated real provider | [Session restrictions](architecture/native-session.md) |

Model-free CLI discovery can still start installed tools. Project tests require separate trust and can execute arbitrary code. Review [known limits](validation/known-limitations.md) before working with private data.

Update this page when admission rules change. Record the platform, CLI version, check scope and date in [validation](validation/README.md).
