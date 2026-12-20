# Known limitations

- [External tools](provider-validation.md) can have capabilities beyond filesystem access. Real calls remain blocked. The [inventory without a model](../TESTING.md#which-tools-a-command-offers-no-model) covers the commands of two versions of each CLI, not a call with a login.
- With live activity switched off, Claude Code prints one final result. The tools it started with and used are then not checked, and its turns are the `num_turns` of that result.
- The November 26 campaign recorded a Codex developer write failure in a native Windows home created by Python 3.13. The [environment check](../architecture/environment.md) now finds it and offers one confirmed change per task. It was measured with the sandbox of codex-cli 0.161.0, not with a development call. The original scope is in the [campaign results](provider-validation.md#phase-25-step-15c-authorized-real-provider-validation-november-26-2026).
- [Windows process supervision](../architecture/process-supervision.md) depends on job assignment and identity. Unknown descendants can prevent a new attempt.
- [Integrity checks](../architecture/integrity.md) detect inconsistent records. A rollback of every related file can remove the evidence needed to detect a rollback.
- [Evidence bundles](../architecture/bundles.md) check integrity. They cannot authenticate the exporter.
- [Project tests](../../SECURITY.md#the-projects-checks) run with your host permissions. Inspect commands before granting consent.
