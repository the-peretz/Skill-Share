# Skill-Share open-source migration

27 December 2026 · Design for review

## Product and boundary

Skill-Share is a self-hosted marketplace for one organization per deployment. Teams discover, submit, review, publish and install versioned AI skills. The first release retains the full platform, including community imports, playground, evaluation, admin tools, team and department permissions, audit history for new activity, CLI and MCP. Public hosting and migration of existing tenant data are outside this release.

Start with fresh Git history. Read only reviewed, tracked files from a fixed source revision. Record the revision and file inventory privately outside the published tree. Export by allowlist into a staging directory ignored by the destination repository. Do not copy the source working tree, Git metadata, local settings, internal documents, incident records, credentials, deployment state, proprietary assets, real user data or existing packages. Inspect text, binary metadata, test fixtures, dependency references and generated artifacts before staging changes. Rewrite environment-specific code and examples before committing them. Use independent copies without links back to the source.

## Runtime and first use

Run `docker compose up -d` from a clean checkout. Compose starts PostgreSQL, a local scanner service, the FastAPI backend with its existing database-backed job worker, and a web container serving the React portal and proxying API requests. Persist database, signing material and skill files in separate named volumes. Generate installation-specific secrets once. Run migrations before readiness and stop on migration failure. Bind the default web entry point to loopback. Keep internal services on the Compose network.

On first use the operator retrieves a short-lived setup token with a documented local command. The setup page exchanges it for the first administrator account in a single transaction. Reject replay, concurrent second setup and setup after initialization. Use password hashing through an established library, rate-limited sign-in, revocable sessions and CSRF protection. Admins create local accounts and assign roles. Production deployments configure a public HTTPS origin and persistent backups.

Use one authorization layer for the portal, CLI, registry and MCP. Map optional OIDC identities by issuer and subject. Keep local account linking explicit. CLI browser login and MCP authorization use the deployment’s configured origin and scoped tokens. Validate audience and scope for each client. Preserve department and team visibility on listings, downloads, updates and administrative actions.

## Submission to installation

1. The API checks membership, validates paths and archive limits, and writes immutable version files through a storage interface. Local storage is the default. S3 is optional. A failed upload cannot create a publishable version.
2. PostgreSQL holds version metadata, review decisions, jobs and audit events. The worker handles scans and evaluations with bounded retries. Finalize generated files before checking coverage. Ignore stale job results for activation and keep their history on the original version.
3. Publication requires approval for the current pending version, a complete safe scan covering every distributable file, and a passing evaluation with at least one executed case and no failures. Missing, malformed, partial or failed checks cannot qualify. Record the reason and offer an authorized retry. Recheck all conditions atomically when activating.
4. Only authorized clients can fetch released packages. Use the same version and file manifest across the portal, CLI, registry and MCP. External sync happens after activation. Retry failures without duplicating releases or changing approval state.

The default installation supports administration, browsing, uploads, scanning and review without cloud accounts. New publication needs an evaluator. Support a local OpenAI-compatible model endpoint without a paid key or an explicitly configured remote provider. Document a reproducible local model setup and an example skill with evaluation cases. No model weights ship in the repository. Until configured, show “Evaluation unavailable” with setup guidance and keep submissions pending. Installing already released skills remains available. Never synthesize a passing result.

Uploaded evaluation cases are data only. Operators control the model endpoint and limits. Do not allow uploaded content to select network destinations or execute commands. Show operators what data leaves the deployment before enabling remote AI features. Redact credentials and sensitive payloads in logs.

## Optional services

| Capability | Behavior |
| --- | --- |
| OIDC and SCIM | Enable independently with explicit configuration. Enforce existing role boundaries and revoke access on deprovisioning. |
| AI review, generation and playground | Use the configured provider. Show unavailable actions with a reason when disabled. Preserve manual evaluation case authoring. |
| Community imports | Require explicit source selection, existing network safety checks and the same review pipeline as uploads. |
| GitHub and Slack | Enable independently. Audit delivery failures and allow retry without blocking local operations. |
| Cloud infrastructure | Provide sanitized Terraform examples for optional AWS deployment. External PostgreSQL, S3 and CDN settings are independent of local startup. |

Disabled integrations require no credentials and initiate no requests. Reject incomplete enabled configuration with field names and remediation steps, never secret values. Retain existing API semantics where possible. Document intentional CLI, package name and configuration changes. Use `skill-share` as the CLI command.

## Graphite portal

Preserve navigation, team discovery, popular skills, search, details, installs, submissions, approvals, playground and administration. Use a new stacked-layer mark and Skill-Share wordmark. Base tokens from the selected preview are canvas `#101215`, surfaces `#181b20`, primary text `#f1f5fa`, secondary text `#acb4bf` and accent `#b8f572` with dark foreground. Use compact sans-serif typography with monospace metadata. Keep status labels explicit, keyboard focus visible and navigation usable on narrow screens. Include empty, loading, error and permission-denied states.

## Delivery and verification

Deliver in order. Each milestone has a separate acceptance check. The first implementation plan covers the foundation and source inventory. Use the inventory to sequence subsequent work without dropping features.

1. **Foundation.** Establish a public-safe inventory of components, dependencies, tests and replacements. Review redistribution rights and preserve required notices. Verify a fresh history, no source links, no private identifiers or secrets, and no writes to the source.
2. **Local runtime.** Bring up the database, API, worker, storage, scanner and identity services. Test clean installs, restarts, migrations, setup races, denied access and no unsolicited external calls. Exercise backup and restore.
3. **Marketplace.** Verify a sample submission through local evaluation, approval, publication and CLI installation. Test rejection, stale results, incomplete scans, unavailable providers, empty evaluations and cross-team access. Exercise package integrity and rollback on storage failure.
4. **Clients and integrations.** Apply Graphite, verify keyboard and mobile workflows, and exercise registry, MCP, playground, community, admin and audit behavior. Test optional services both disabled and enabled using isolated fixtures. Include failed delivery and retry cases.
5. **Release readiness.** Run backend and CLI tests, real PostgreSQL checks, portal lint, tests and production build, container smoke tests and dependency audits. Use bounded jobs with limited workers. Compare every inventory entry to test evidence. Check a fresh checkout with no private network access or internal credentials.

Prepare README, deployment and upgrade guides, sample configuration, contribution and security policies, code of conduct, CI and synthetic examples. Target Apache License 2.0 for code cleared for release. Include the full license and applicable notices, and replace or exclude material without redistribution rights. Review history and built distributions for secrets, private references and bundled assets before any public release. Publishing repositories, packages or images requires separate authorization.
