# Identity and access for Skill-Share

## Outcome

An administrator can connect one OIDC provider, map its groups to skills and roles, and answer who has access, why, and which actions occurred. Keep current local and manually linked installations working until an administrator opts in. Keep a separate active local administrator for recovery.

## Administration → Identity & Access

- **Provider** offers JumpCloud, Okta, Entra ID, Keycloak and generic OIDC setup guidance using one configurable client. Show the exact callback derived from the deployment origin. Configure issuer, client credentials, endpoints, scopes, group claim path, client authentication method and callback mode. Existing environment settings take precedence and appear read-only. Keep SCIM configuration independent.
- **Test connection** validates issuer metadata and signing keys, then runs a separate administrator-bound test sign-in using the candidate settings. Show claim availability, matched groups, proposed permissions, conflicts and missing requirements. No account creation, grants or session replacement during tests. Require a successful test of the exact configuration before activation. Retain working settings on failure.
- **Mappings** maps exact case-sensitive group values to existing teams, a department, scoped management or explicitly confirmed administrator rights. Management includes membership. Preview the effect on existing users before opting them in. Never interpret raw provider roles as grants.
- **Access** lets administrators search by user or skill. Reuse catalog and review policy for visibility, ownership, draft access and review eligibility. Explain each result using membership, mapping, local grant, global visibility and release state. Distinguish current access from recorded installations and show last synchronization and expiry.
- **Activity** filters paginated audit records by actor, skill, action and time. Record successful individual skill views, package requests, install changes, submissions, review decisions, sign-ins and permission changes. Include version and client where available. A download records a server request, not proof of local execution. No retroactive events.

## Identity lifecycle

Keep manual linking as the default. Enable managed access per provider with explicit enrollment of existing linked non-admin users. Keep local recovery administrators outside group control. Enable first-login creation separately. Only create a new managed account for an allowed group with a verified unique email. Identify users by issuer and subject. Reject collisions with existing email or subject and require an administrator to resolve them. Never reactivate a disabled account on sign-in.

For managed users, replace team, department, manager and administrator grants from verified ID token claims on each sign-in. Block password login and local grant edits. Keep local accounts independent. Require an explicit administrator action to convert account management modes, with fresh credentials and cleared grants on return to local control. A managed administrator must not edit provider trust, mappings or recovery accounts.

Apply multiple team matches together. Reject conflicting departments, missing or incomplete group data, provider overage indications and unmatched users. On a verified identity losing valid access, commit revocation even if login fails. Preserve existing team AND department requirements and independent review policy. Protect against stale callbacks and concurrent mapping edits by checking configuration revision under lock.

## Revocation and operations

Revoke portal, CLI, npm and MCP access and outstanding device approvals on managed grant changes, unlinking, local suspension or SCIM deactivation. Invalidate affected grants and require fresh login on mapping or trust changes. SCIM Users remains scoped to accounts it provisions. Keep SCIM-managed accounts non-admin and preserve deactivation even after mappings change.

OIDC supplies a snapshot at sign-in. Bound every managed session and derived device credential by the same one-hour deadline from the last verified sign-in. Require sign-in again after expiry. A directory-only removal can take up to that hour to take effect. No background directory polling or SCIM Groups dependency. Document immediate suspension through local administration or supported SCIM Users deactivation.

## Trust and verification

Restrict settings to local recovery administrators. Encrypt secrets outside plaintext database fields using a server-held key. Never echo stored secrets. Block private and unsafe network destinations, redirects and credential reuse across changed endpoints. Use HTTPS, PKCE, single-use state, nonce, issuer, audience and signature checks. Redact provider payloads and credentials in errors and audit data. Keep previous manual OIDC behavior available when managed mode is disabled.

Verify with synthetic OIDC and SCIM fixtures, policy tests, disposable Compose and desktop/mobile browser checks. Cover failed tests and rollback, state replay, collisions, conflicting or missing groups, privilege changes, expiry across clients, disabled accounts, recovery, access explanations and audit privacy. Document provider-specific setup and distinguish simulated coverage from live provider validation. No customer credentials, real directory modifications or public release during development.
