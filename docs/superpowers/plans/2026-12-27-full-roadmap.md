# Skill-Share 0.3.0 through 1.0.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Use the checkboxes below for progress.

**Goal** Complete the outstanding access, authoring, operations, client and deployment workflows identified in the comparison against 0.2.0.

**Architecture** Extend the existing FastAPI, PostgreSQL, React, Python CLI and MCP services. Use one permission model, immutable published files, a transactional delivery queue and additive Alembic migrations. See [design decisions](../specs/2026-12-27-roadmap-design.md).

**Execution** Work on a local feature branch. For each item write a failing regression, demonstrate it, implement the smallest working vertical change, run the indicated check and review the diff for spec and quality before committing. Mark complete only after verification. Keep fixtures synthetic. Run one heavy job at a time. Dates and version numbers below describe targets, not published artifacts.

## 0.3.0 · Enterprise access and distribution

- [x] **01 · Multiple departments.** Extend tests/identity_smoke.py, tests/marketplace_smoke.py and tests/access_contract.py. Backfill user_departments(user_id, department_id, is_manager) from scalar columns in backend/migrations/versions/0015_departments.py. Update backend/identity.py, access.py, marketplace.py, reporting.py and mcp_server.py. Return department_ids and managed_department_ids plus scalar compatibility fields. Validate manager subsets. Keep one department per skill and enforce the team intersection. Default managed mappings to reject conflicting departments until previewed opt-in. Update portal/src/model.ts, people.tsx, editor.tsx and mappings.tsx. Prove removal of one grant retains unrelated access after reauthentication.
- [x] **02 · Automatic distribution.** Add department assignments to backend/distribution.py and a migration after 0015. Expose authorized add/remove controls and list personal and automatic sources separately in portal/src/catalog.tsx. Derive effective subscriptions from approved visible releases and current memberships. Exercise personal overlap, dual scope, inactive accounts and CLI sync in tests/distribution_smoke.py. Never prune local files solely on lost access.
- [x] **03 · MCP OAuth.** Add backend/mcp_oauth.py, migration and portal consent view, register in backend/app.py and portal/src/main.tsx and route discovery through portal/routes.inc. Use a maintained OAuth library, explicit registered redirects, S256 PKCE, resource binding, one-use codes, exact audience, expiry and scope checks. Keep device tokens. In tests/oauth_smoke.py verify discovery, denial, reuse, wrong client, expired credentials and directory revocation.
- [x] **04 · Client setup.** Extend cli/skill_share.py with preview, apply and undo for Claude Code marketplace/MCP and scoped npm configuration. Keep bearer values out of printed output. Preserve unrelated settings, reject links, atomically write private backups and refuse to undo over subsequent edits. Test temporary homes and repeated execution in tests/distribution_files.py. Document CLI, npm and MCP setup in docs/clients.md.
- [x] **05 · Repository scanning.** Extend backend/analyzer.py with a bounded tree inventory and per-skill results. Add an optional SkillSpector adapter for local repository snapshots with a fixed command, limits, sanitized diagnostics and explicit coverage status. Provide a portal report in portal/src/editor.tsx. Test binary files, links, timeouts, malformed responses and skipped files in tests/test_analyzer.py. Keep the mandatory release scan independent.

## 0.4.0 · Authoring and discovery

- [x] **06 · Persistent drafts.** Add backend/drafts.py and a private user-owned drafts table. Include revision checking, resume, explicit save and discard in portal/src/editor.tsx. Validate ownership and scope again on submission, and never publish on save. Test concurrent edits, isolation, revoked permissions and browser reload in tests/browser_smoke.py.
- [x] **07 · Bundle imports.** Add backend/bundles.py to validate .skill and ZIP archives in memory against existing manifest limits. Reject traversal, collisions, links, encryption, excessive expansion and missing SKILL.md. Preview contents in portal/src/editor.tsx and preserve an existing draft on failure. Cover round-trip and malformed archives in tests/test_bundles.py.
- [x] **08 · AI evaluation cases.** Extend backend/connectors.py and portal/src/editor.tsx. Request structured candidate cases through the configured gateway. Validate input and expected results using the existing case model. Require author selection before insertion. Test invalid output, limits and gateway failure in tests/connectors_contract.py.
- [x] **09 · Resource planning and generation.** Add validated supporting-file plans and per-file generation in the editor. Require explicit acceptance and path validation, with no automatic overwrite. Run cases and full scan after changes. Test duplicate paths, oversized responses and cancellation using tests/model_fixture.py and tests/browser_smoke.py.
- [x] **10 · Guided repair.** In portal/src/catalog.tsx and editor.tsx show failed checks, propose a bounded repair, compare against the old package and resubmit as a new version. Preserve the previous release. Test independent approval and stale results in tests/marketplace_smoke.py.
- [x] **11 · Shared community catalog.** Add backend/community.py, a provenance table and portal/src/community.tsx. Store submitted public GitHub references and review state, validate public destinations, pin imports to immutable content and show origin. Require review before sharing. Reuse normal release gates. In tests/connectors_smoke.py verify moderation, changed sources, withdrawal and inaccessible content.

## 0.5.0 · Administration, client packaging and operations

- [x] **12 · Team and department pages.** Add portal/src/groups.tsx and navigation in main.tsx. List only visible releases, scoped managers and effective installs. Include search and empty states. Verify cross-department privacy and mobile layout in tests/browser_smoke.py.
- [x] **13 · Department notifications.** Add encrypted department Slack settings and test actions in backend/connectors.py and portal/src/connectors.tsx. Allow authorized configuration only. Verify recipient isolation, redaction, disabled hooks, failure handling and retry in tests/connectors_contract.py.
- [x] **14 · GitHub plugin mappings and republish.** Add destination allowlists and path validation, preview and audit, plus an idempotent explicit republish action for eligible releases. Recheck scope and version at delivery. Verify deduplication, outdated jobs and restricted releases in tests/connectors_smoke.py.
- [x] **15 · Permanent deletion.** Add an administrator-only preview and exact-version confirmation in backend/marketplace.py and portal/src/catalog.tsx. Block concurrent activation, cancel pending work, revoke distribution, purge package bytes through backend/storage.py with retry and retain a minimal audit record. Verify in a disposable installation only with tests/marketplace_smoke.py.
- [x] **16 · MCP parity.** Extend backend/mcp_server.py and docs/clients.md with authored skills, scoped evaluation and scan results, resource generation, repair/resubmit, skill-specific audit and confirmed admin deletion. Preserve author/reviewer separation. Test cross-scope denials in tests/distribution_smoke.py.
- [x] **17 · Installer and Homebrew.** Add scripts/install.sh, a Homebrew formula template and generation in scripts/release.py. Pin the downloaded wheel checksum, install in an isolated environment and verify version. Test in a temporary prefix with no host changes. Do not publish a tap during development.
- [x] **18 · Built-in guides.** Add portal/src/guide.tsx with navigation to first setup, authoring, review, model configuration, identity, installation and troubleshooting. Test all internal links and permission-dependent actions in tests/browser_smoke.py.

## 1.0.0 · Hardening

- [x] **19 · AWS Terraform stack.** Add deployment/terraform/stack/ for network, HTTPS load balancer, ECR, ECS API/web/scanner, migration task, private PostgreSQL, encrypted S3, secret references, logs, backups and alarms. Reuse the storage module where appropriate. Document DNS, certificate and image inputs, costs, rollback, restore and tear-down. Run terraform fmt -check -recursive and terraform init -backend=false then terraform validate. No cloud deployment.
- [x] **20 · Upgrade and recovery.** In tests/recovery_smoke.py rehearse upgrades from 0.2.0, legacy membership backfill, key restore, interrupted delivery and database/package recovery. Document migration compatibility, rollback boundary and access reconciliation in docs/operations.md.
- [x] **21 · Final compatibility review.** Update docs/parity.md, docs/verification.md, SECURITY.md and README.md. Verify all bounded suites, dependency audits, protected configuration, complete CLI packaging, source ZIP and checksums. Record unsupported behavior and untested live providers. No upload, infrastructure apply, destructive live actions or release in this workstream.

## Verification commands

Run from the project root in a disposable checkout, with a per-command timeout and serial Compose builds. Use the individually named smoke file for each work item. Contract files are invoked by the corresponding smoke runner.

```sh
python3.12 -B -m unittest discover -s tests -v
python3.12 -B tests/distribution_files.py
npm --prefix portal ci --ignore-scripts --no-audit --no-fund
npm --prefix portal run lint
npm --prefix portal test
npm --prefix portal run build
COMPOSE_PARALLEL_LIMIT=1 python3.12 -B tests/federation_smoke.py
git diff --check
```

The final clean-checkout run executes every tests/*_smoke.py sequentially, with the browser suite last. Require successful exits, no leaked credentials, no unowned test resources and a clean working tree. Record external validation separately.

## Local verification record

Implementation commit `9a1052c` passed the complete serial run with OAuthLib 4.0.1. All ten smoke suites passed. The connector and deployment suites passed again with additional assertions for reviewed content and version-specific S3 cleanup. Python unit discovery passed 14 tests, CLI checks passed five and the portal passed 12 tests, lint, type checking and the production build. Both dependency audits and the branch secret scan passed. Terraform formatting, two stack tests, backend-disabled initialization and validation passed using AWS provider 6.75.0. The local release build checked the source manifest, hashes, wheel and offline installer. Ruby syntax was checked separately.

The checkboxes record implementation and local verification. No new release was published, and no cloud resources were provisioned. No live identity, gateway, messaging, GitHub export, third-party scanner, Homebrew installation or third-party MCP client was used. See [verification boundaries](../../verification.md).
