# Known limitations

- [External tools](provider-validation.md) can have capabilities beyond filesystem access. Real calls remain blocked.
- The November 26 campaign also recorded a Codex developer write failure in a native Windows home created by Python 3.13. Its scope is documented in the [campaign results](provider-validation.md#phase-25-step-15c-authorized-real-provider-validation-november-26-2026).
- [Windows process supervision](../architecture/process-supervision.md) depends on job assignment and identity. Unknown descendants can prevent a new attempt.
- [Integrity checks](../architecture/integrity.md) detect inconsistent records. A rollback of every related file can remove the evidence needed to detect a rollback.
- [Evidence bundles](../architecture/bundles.md) check integrity. They cannot authenticate the exporter.
- [Project tests](../../SECURITY.md#the-projects-checks) run with your host permissions. Inspect commands before granting consent.
