# Infrastructure scope

Provider selection and IaC tooling are pending **ARC-OQ-002**. This directory
documents what must be versioned once that decision is approved; it does not
provision an environment. Do not treat local preview defaults as managed policy.

| Environment | Data and configuration |
| --- | --- |
| Local | SQLite fallback and synthetic fixtures only. Never use a shared environment's credentials locally. |
| Persistent staging | Separate deployment, managed PostgreSQL instance, backups, secret store scope, and access roles. Use only generated accounts, requests, notes, and import fixtures. Never restore, copy, or sample production records or backups here. |
| Production | Separate deployment, managed PostgreSQL instance, backups, config, and credentials. Restrict access to approved operators and services. |

After ARC-OQ-002, commit reviewed, version-pinned IaC and non-secret environment
configuration for:

- **Application:** deploy one immutable image digest containing FastAPI and the
  compiled React assets. Serve both from one HTTPS origin, configure the exact
  `AUTH_ORIGIN`, restrict trusted proxies, and probe `/api/health`. Run schema
  migrations as a separate job before releasing traffic. Enforce a managed
  PostgreSQL URL in deployment checks; SQLite is for local preview only.
- **PostgreSQL:** use private database connectivity where supported, document
  and approve any exception, verify TLS server identity, and enable encryption at
  rest. Separate service, migration, import, and restricted audit-reader access
  using the grants in the [project README](../README.md#postgresql-migrations-and-audit-access).
  Only the migration job receives the migrator credential. Inject secret values
  from the environment's platform secret store, not IaC variables committed to
  git, IaC state, build inputs, or image layers. Document and rehearse rotation.
- **Backups and monitoring:** configure encrypted managed backups, narrowly scoped
  restore permissions and isolated restore networking, retention and deletion,
  and operator alerts for health, latency, errors, database capacity, and backup
  failures. Record backup cadence, restore settings, and routing after approval.

Rehearse provisioning from versioned configuration in synthetic staging. Attach
the IaC revision, environment isolation and encryption evidence, role and
networking checks, and sanitized backup/alert configuration to the
[release checklist](../docs/release-runbook.md). Do not attach secrets, IaC
state, or employee data.
