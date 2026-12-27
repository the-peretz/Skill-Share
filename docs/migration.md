# Skill-Share migration inventory

The foundation inventory covers 362 tracked files at a fixed revision. It contains metadata only. No application code has been imported. The independently written [local runtime](../README.md) starts FastAPI and PostgreSQL 16 with Docker Compose. It provides health checks and stores an installation ID through a transactional Alembic migration. Marketplace features are still planned.

| Area | Review for reuse | Replace | Exclude |
| --- | ---: | ---: | ---: |
| Backend | 146 | 10 | 0 |
| Portal | 91 | 12 | 5 |
| CLI | 17 | 3 | 1 |
| CI, tooling and infrastructure | 0 | 20 | 0 |
| Other files, documentation and examples | 0 | 0 | 57 |
| **Total** | **254** | **45** | **63** |

Review candidates include tests. Each file still needs a content and rights check. Replace build inputs, package metadata, deployment settings and environment-specific fixtures with public equivalents. Exclude old distributions, branded images, operational records and private examples. Keep the detailed report local. The inventory script reads committed tree metadata only and refuses to overwrite an existing report.

## Migration order and acceptance tests

| Component | Dependencies and migration work | Evidence required |
| --- | --- | --- |
| Database and API | FastAPI, SQLAlchemy, asyncpg and Alembic. Establish a PostgreSQL schema for empty installations and split local configuration from optional providers. | Start from an empty volume, rerun migrations, restart and restore a backup. A migration failure prevents readiness. |
| Identity and tenancy | Replace fixed identity configuration with local sessions, single-use admin setup and optional OIDC and SCIM. Share team and department policy across clients. | Race two setup attempts, revoke a user, check cross-team denial and confirm audit records. |
| Storage and packaging | Move cloud SDK calls behind a local volume or S3 adapter. Generate registry and downloadable packages from the same immutable manifest. | Reject unsafe paths, test partial writes and compare package contents across clients. |
| Jobs and scanning | Keep the PostgreSQL queue and bound worker retries. Verify the local scanner service contract separately from the SkillSpector repository scanner dependency. | Exercise unavailable scanners, incomplete coverage, unsafe findings, retries and stale versions. |
| Evaluation and approvals | Replace the fixed AI gateway with operator-selected local or remote models. Keep submitted cases as data. | Without an evaluator, show the reason and leave submissions pending. Require approval, a safe covering scan and a nonempty passing run for the same version. |
| Portal | Retain React, TypeScript, Vite, React Query and routing. Apply Graphite tokens and original artwork to discovery, submission, playground, reviews and administration. | Run Vitest, lint and production build. Check keyboard navigation, narrow screens, permission failures and empty states. |
| CLI and MCP | Repackage the Typer, Rich and HTTPX client as `skill-share`. Configure the MCP server and OAuth clients from the installation origin. | Exercise browser login, install, sync, token expiry and audience and scope rejection. |
| Community and integrations | Preserve URL validation and review requirements. Make GitHub sync and Slack delivery opt-in. | Block unsafe imports and verify disabled services make no requests. Retry delivery without duplicate publication. |
| CI and deployment | Regenerate dependency locks. Replace private runners, credentials and deployment targets with isolated CI, Compose and optional Terraform examples. | Run bounded Python and portal tests, PostgreSQL checks, dependency audits and a clean container smoke test without private network access. |

## Release constraints

Apache 2.0 is the intended project license. No top-level license or notice was found in the reviewed snapshot. Document permission to redistribute the relevant code and tests before importing them for release. Preserve required attribution and replace any material without clearance. Check direct and transitive dependencies against regenerated locks, including the Git-pinned scanner, frontend assets and container images. Track provenance and notices separately from the private inventory. Do not ship model weights or old package archives.

## Next milestone

The Compose smoke test verifies a clean start, installation ID persistence across container recreation, and readiness during schema and database outages. Next, restore a backup into a fresh database and verify that a failed migration rolls back and prevents readiness. Then add single-use administrator setup, local storage and background workers. The first end-to-end publication test will use a synthetic skill, a local scanner and a configured local model.
