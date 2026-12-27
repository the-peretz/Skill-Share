# Local preview verification

The 2026-12-27 verification run used a clean detached checkout of `bd32864` with PostgreSQL 16, Docker Compose, Node and Chromium. The packaging commit adds documentation and local artifact exclusions. No application changes followed that run.

| Check | Result |
| --- | --- |
| Inventory boundaries and environment isolation | 3 tests passed |
| Client archive and file safety | 3 tests passed |
| Portal install, lint, type checking and production build | Passed with two Lucide module directive warnings |
| Portal model and permission checks | 10 tests passed |
| Browser journey | First administrator, submission, approval, evaluation, verified download, personal install, narrow layout and sign-out passed |
| Runtime and recovery | Restart, installation identity, unavailable database, recovery, restore and migration refusal passed |
| Identity and federation | Setup races, revocation, device grants, simulated OIDC and SCIM passed |
| Marketplace and distribution | Version checks, scoped management, package integrity, CLI, npm pack and MCP passed |
| Optional integrations and deployment | Mocked provider contracts, TLS database and simulated S3 passed |
| Dependency checks | Python and npm audits passed on the tested locks. Terraform formatting and validation passed. |

[Run these checks again](verification.md) after changing the application or dependencies. The Compose row groups above account for nine separate smoke suites. CI configuration was linted locally. No hosted workflow, public deployment or live provider test was performed.

## Before external publication

- Confirm authorization to release the independently authored project and its name. Keep the private migration inventory out of distributions.
- Verify the [reporting channel](../SECURITY.md) is enabled and monitored.
- Review [dependency notices](../THIRD_PARTY_NOTICES.md) and the [compatibility boundaries](migration.md). Container images need their own layer and runtime review.
- Use the [deployment guide](../deployment/README.md) for an isolated staging rehearsal with authorized providers. Decide whether reviewers may approve their own submissions. The current policy allows eligible reviewers to do so.
- Test representative skills with the intended scanner and model. A fixture pass cannot establish real-world model quality or comprehensive threat detection.
