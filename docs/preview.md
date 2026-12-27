# Skill-Share 0.1.0 release candidate verification

The 2026-12-27 verification run used a clean detached checkout of `db75876` with PostgreSQL 16, Docker Compose, Node and Chromium. Only documentation changed after the acceptance run.

| Check | Result |
| --- | --- |
| Inventory, environment isolation, secret files and analyzer | 8 tests passed |
| Client archive and file safety | 3 tests passed |
| Portal install, lint, type checking and production build | Passed with two Lucide module directive warnings |
| Portal model and permission checks | 12 tests passed |
| Browser journey | First administrator, gateway testing and rotation, approval policy, submission, comparison, restoration, verified download, personal install, narrow layout and sign-out passed |
| Runtime and recovery | Peer identity, upgrade, restart, database failure, recovery of package and gateway key on fresh volumes, and migration refusal passed |
| Identity and federation | Setup races, revocation, device grants, simulated OIDC and SCIM passed |
| Marketplace and distribution | Version checks, scoped management, package integrity, CLI, npm pack and MCP passed |
| Optional integrations and deployment | Mocked provider contracts, HTTPS, TLS database, role separation, request size limits and simulated S3 passed |
| Dependency checks | Python and npm audits passed on the tested locks. Terraform formatting and validation passed. |

[Run these checks again](verification.md) after changing the application or dependencies. The Compose row groups above account for nine separate smoke suites. CI configuration was linted locally. No hosted workflow, public deployment or live provider test was performed.

## Release artifacts

The [release guide](releasing.md) explains how to build the source ZIP, CLI wheel and SHA-256 manifest, verify the wheel offline and protect manual publication. See the [workflow comparison](parity.md) for compatibility limits. The GitHub workflow was checked locally. Publishing requires the approved repository, tag, permissions and environment.

## Before external publication

- Confirm authorization to release the independently authored project and its name. Keep the private migration inventory out of distributions.
- Verify the [reporting channel](../SECURITY.md) is enabled and monitored.
- Review [dependency notices](../THIRD_PARTY_NOTICES.md) and the [compatibility boundaries](migration.md). Container images need their own layer and runtime review.
- Use the [deployment guide](../deployment/README.md) for an isolated staging rehearsal with authorized providers. Production defaults to a distinct reviewer for every version. Local onboarding allows self-approval.
- Test representative skills with the intended scanner and model. A fixture pass cannot establish real-world model quality or comprehensive threat detection.
