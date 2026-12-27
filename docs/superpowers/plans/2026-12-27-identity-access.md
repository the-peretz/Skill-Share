# Identity and Access Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal** Connect OIDC authentication with SCIM provisioning, enforce current permissions and explain access and activity in the portal.
**Architecture** One installation stores encrypted provider settings and policy revision. Serialize directory and account changes under the installation lock, materialize effective grants using existing users and user_teams, revoke sessions and devices transactionally. PostgreSQL, FastAPI, React and disposable Compose tests.

### 1. Directory and policy
- [x] In tests/federation_smoke.py exercise GET /scim/v2/Groups, membership PATCH and login after removal. Expect missing route before changes.
- [x] Add backend/migrations/versions/0012_directory.py, backend/scim_groups.py, extend backend/scim.py for core users, discovery, group provisioning and secret management. Keep existing proxy path. Reject non-directory members, preserve inactive state, reserve deleted identifiers.
- [x] Add backend/access.py and backend/migrations/versions/0013_access.py. Use immutable group keys, preview mappings and enrollment, local suspension, recovery controls, group resolution and transactional revocation. Update backend/identity.py for password and device restrictions and shared expiry. Include routers in backend/app.py.
- [x] Run python3.12 -B tests/federation_smoke.py and tests/identity_smoke.py. Expect zero exit. Review spec then quality and commit.

### 2. OIDC
- [x] Extend tests/federation_smoke.py for configuration test, stale callback, OIDC-only creation, invalid groups, combined account binding and revocation. Expect failures before policy integration.
- [x] Update backend/federation.py and add backend/provider.py and migration 0014 for encrypted configuration and administrator-bound test callbacks. Apply exact issuer, subject and optional confirmed stable identifier, deny fallback, require fresh proof before activation. Preserve environment mode.
- [x] Repeat federation smoke and check link, expiry, disabled users and independent recovery access. Review and commit.

### 3. Administration
- [x] Extend tests/browser_smoke.py for identity configuration, preview, access explanations and audit filters on desktop and mobile. Verify missing controls before adding screens.
- [x] Implement backend/reporting.py and instrument backend/marketplace.py and backend/distribution.py for successful reads. Use existing catalog and review rules. Add portal/src/access.tsx and integrate portal/src/main.tsx, portal/src/federation.tsx and portal/src/styles.css. Use one-time secret display and separate sign-in test window.
- [x] Run npm ci, npm run lint, npm test and npm run build in portal, then python3.12 -B tests/browser_smoke.py. Expect zero exit. Review and commit.

### 4. Verification
- [x] Document modes, provider setup, trust, delay and recovery in docs/federation.md and link README.md. Verify mock coverage separately from live services.
- [x] Run python3.12 -B -m unittest discover -s tests, python3.12 -B tests/distribution_files.py and each tests/*_smoke.py sequentially with time limits. Check git diff --check, clean working tree and test cleanup. Review the whole branch before local integration. No push or release.

### Required regression cases in tests/federation_smoke.py
- [x] Task 1 tests atomic rollback of mixed invalid SCIM requests and concurrent device exchange vs removal, then checks every issued credential.
- [x] Task 2 denies unsafe provider destinations, redirects and reuse of credentials after endpoint edits. Assert failed candidate test preserves working settings. Verify OIDC-only missing group denial commits grant removal, invalidating portal, CLI, npm, MCP sessions and pending device approvals.

## Verification results

All nine disposable Compose suites passed during development, including the signed mock OIDC flow, SCIM membership and token lifecycle, revocation during device exchange, recovery and Chromium desktop/mobile journey. Portal lint, TypeScript, 12 portal tests, production build, eight Python unit tests and three distribution checks passed. Final mode-switch fixes passed federation, portal, browser and deployment checks. No live provider tests or external releases were performed.
