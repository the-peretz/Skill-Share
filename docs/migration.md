# Skill-Share migration inventory

The foundation inventory covers 362 tracked files at a fixed revision. It contains metadata only. No application code has been imported. The independently written [local runtime](../README.md) starts FastAPI and PostgreSQL 16 with Docker Compose. It provides health checks and stores an installation ID through a transactional Alembic migration. The public-facing implementation was written independently because the snapshot did not establish redistribution rights. See the [quick start](../README.md) to run the marketplace.

| Area | Review for reuse | Replace | Exclude |
| --- | ---: | ---: | ---: |
| Backend | 146 | 10 | 0 |
| Portal | 91 | 12 | 5 |
| CLI | 17 | 3 | 1 |
| CI, tooling and infrastructure | 0 | 20 | 0 |
| Other files, documentation and examples | 0 | 0 | 57 |
| **Total** | **254** | **45** | **63** |

Review candidates include tests. Each file still needs a content and rights check. Replace build inputs, package metadata, deployment settings and environment-specific fixtures with public equivalents. Exclude old distributions, branded images, operational records and private examples. Keep the detailed report local. The inventory script reads committed tree metadata only and refuses to overwrite an existing report.

## Implemented surfaces and evidence

These checks use disposable data. They establish behavior for the new interfaces. They do not certify exact parity with another deployment.

| Component | Implementation | Reproducible check |
| --- | --- | --- |
| Database and API | FastAPI, asyncpg, Alembic, PostgreSQL 16 and persistent installation identity | `tests/runtime_smoke.py` and `tests/recovery_smoke.py` exercise restart, database failure, restore and unknown revision refusal. |
| Accounts | Single-use administrator setup, local sign-in, teams, departments, audit and revocable device grants | `tests/identity_smoke.py` covers setup races, permissions, session expiry rules and revocation. |
| Optional identity | Explicit OIDC account links and SCIM Users | `tests/federation_smoke.py` uses a synthetic issuer. Review the supported subset in [federation](federation.md). |
| Storage and infrastructure | Local volume or S3, PostgreSQL over TLS and optional Terraform examples | `tests/deployment_smoke.py` uses a disposable TLS database and simulated S3. See [deployment](../deployment/README.md). |
| Publishing | Immutable text packages, worker leases, scans, model checks, version decisions and retries | `tests/marketplace_smoke.py` checks unavailable and simulated model behavior, manager permissions and revocation, failed writes, stale submissions and damaged packages. |
| Portal | React, TypeScript and Vite with the Graphite theme | Portal unit tests, lint, production build and `tests/browser_smoke.py` cover first use through installation and mobile sign-out. |
| Clients | Python CLI, npm registry and scoped MCP tools | `tests/distribution_files.py` and `tests/distribution_smoke.py` exercise subscriptions, device grants, archive handling and a real npm download. |
| Imports and notifications | Public GitHub preview, AI drafting and review, GitHub pull requests and Slack | `tests/connectors_smoke.py` uses mocked outbound requests with real database transactions. |

## Compatibility boundaries

- This is a new installation. There is no automatic migration of users, sessions, installed packages, audit history or tenant data.
- Packages contain bounded UTF-8 text. The scanner inspects every file with a limited set of static rules. It does not run untrusted code, ingest arbitrary repository archives or replace a full security audit.
- The community workflow accepts local text and optionally one file from a public GitHub repository. The server does not fetch arbitrary user-supplied URLs.
- The CLI and MCP use explicit first-party device grants. They do not configure other applications, write credentials into discovery URLs or provide a general-purpose third-party OAuth broker. npm metadata advertises the current release.
- Migration 0008 adds [team and department managers](identity.md#team-and-department-managers) for portal reviews. Administrators assign these roles explicitly. Managers need every membership required by a skill and must manage at least one of its groups. Global reviews remain administrator-only. MCP has no tool for permanent deletion.
- A successful automated run establishes integration behavior with test doubles. It does not verify a live model, an external organization, cloud permissions or third-party delivery.

## Release boundary

Apache 2.0 applies to the original Skill-Share work. Keep private inventory files and tenant material outside distributions. Do not import legacy code, branding, test data or operational artifacts without documented redistribution rights. Review attribution for all dependencies and container layers before distributing built images. No model weights are bundled. Confirm the reporting channel in [SECURITY.md](../SECURITY.md) before public launch.
