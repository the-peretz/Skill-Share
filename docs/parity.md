# Workflow parity audit

This review compares the initial public preview against the fixed reference inventory. It covers user workflows and static route and command inspection. No tenant data, private services or live providers were used. The two installations have distinct schemas, credentials and package identities.

| Workflow | Available in the initial preview | Difference and release impact |
| --- | --- | --- |
| Discover and navigate | Search, filter by team and status, sort by popularity, details, installs | Discovery combines several entry points. Separate department, team detail and guide pages are absent. |
| Author | Text files, supporting files, test cases, scoped submission and revision | No persistent drafts, archive picker, changelog or repair wizard. Long forms can lose work. |
| Review | Queue, role checks, per-case results, retries, immutable versions and history | No rejection feedback, visual comparison or restore-as-new-version flow. MCP can compare two releases. |
| Publish | Bound approval, complete file coverage and nonempty passing cases on one version | The built-in scanner uses static text rules. No general repository scanner. A successful scan is a limited signal. |
| Install | All twelve CLI command names, verified file sets, CLI, npm, MCP and browser downloads | Personal subscriptions replace automatic department installs. No automatic configuration of other clients. Device approval replaces browser callback automation. External clients must opt in. |
| Manage | Administrators, owners, team and department managers, audit events and delivery retries | No per-department notification settings, release mappings, manual republish after success or permanent skill deletion. Restricted releases stay local. |
| Identity | Local and optional OIDC login, SCIM Users, membership enforcement, revocation | SCIM Groups and general OAuth discovery are absent. Account links require explicit issuer and subject. MCP reviewer scope requires an administrator. |
| Community | Local file and opt-in single-file public GitHub preview | No shared URL catalog or unrestricted repository ingestion. Review imported content before submission. |
| AI | Draft generation, review, playground and evaluation | No guided case generation, resource planning, automated repair or repository analysis. The preview required operator settings for gateway configuration. |
| MCP | Discovery, versions, files, comparison, subscriptions, optional author and reviewer tools | No general OAuth broker, authored-skills resource, repair wizard or permanent deletion. Audit access is global and requires reviewer scope. |
| Deployment | Local Compose and optional TLS PostgreSQL, S3 and private bucket Terraform example | The local socket initially permits database administrator access. The cloud example provides storage infrastructure only. It does not provision an entire environment. |

## Priorities

1. Make gateway configuration possible for a workspace administrator without editing server files. Keep environment-managed settings authoritative.
2. Protect the review boundary, improve database isolation and test backup and restore of real packages.
3. Add review feedback, version comparison and a safe way to resubmit previous content. Preserve a separate decision and new checks for every submission.
4. Treat client configuration, automatic enrollment, repository scanning, federation and destructive lifecycle operations as compatibility decisions. Do not silently rewrite client settings, expose credentials in URLs or widen existing device grants.

See [the verification guide](verification.md) for local execution and [the migration inventory](migration.md) for scope and test families.
