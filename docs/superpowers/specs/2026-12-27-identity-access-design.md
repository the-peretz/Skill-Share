# Identity and access for Skill-Share

## Outcome

An administrator can connect one directory using OIDC for sign-in and SCIM 2.0 for user and group provisioning, map its groups to skills and roles, and answer who has access, why, and which actions occurred. Keep current local and manually linked installations working until an administrator opts in. Keep a separate active local administrator for recovery.

## Administration → Identity & Access

- **Provider** offers JumpCloud, Okta, Entra ID, Keycloak and generic OIDC setup guidance using one configurable client. Show the exact callback derived from the deployment origin. Configure issuer, client credentials, endpoints, scopes, group claim path, client authentication method and callback mode. Existing environment settings take precedence and appear read-only. Allow separate activation of SCIM and OIDC with a recommended combined mode.
- **Provisioning** shows the public HTTPS SCIM base URL, enabled operations, last successful provisioning change and sanitized errors. A local recovery administrator can generate a high-entropy bearer token once, rotate or revoke it. Persist only its digest. Respect read-only environment configuration. Verify inbound connectivity with the provider’s authenticated GET /Users and report group sync separately. Document JumpCloud’s group management toggle and attribute mappings.
- **Test connection** validates issuer metadata and signing keys, then runs a separate administrator-bound test sign-in using the candidate settings. Show claim availability, matched groups, proposed permissions, conflicts and missing requirements. No account creation, grants or session replacement during tests. Require a successful test of the exact configuration before activation. Retain working settings on failure.
- **Mappings** maps immutable SCIM group resource IDs in combined mode or exact case-sensitive claim values in OIDC-only mode to existing teams, a department, scoped management or explicitly confirmed administrator rights. Management includes membership. Preview the effect on existing users before opting them in. Never interpret raw provider roles as grants.
- **Access** lets administrators search by user or skill. Reuse catalog and review policy for visibility, ownership, draft access and review eligibility. Explain each result using membership, mapping, local grant, global visibility and release state. Distinguish current access from recorded installations and show last synchronization and expiry.
- **Activity** filters paginated audit records by actor, skill, action and time. Record successful individual skill views, package requests, install changes, submissions, review decisions, sign-ins and permission changes. Include version and client where available. A download records a server request, not proof of local execution. No retroactive events.

## Identity lifecycle

### Combined OIDC and SCIM (recommended)

OIDC authenticates. SCIM owns account lifecycle and memberships. The local mapping policy converts memberships to grants. Only an active SCIM-provisioned user with an allowed mapping and a valid OIDC link can sign in as a managed user. Disable first-login account creation in combined mode. Neither stale token groups nor an OIDC login can restore revoked access. A group claim is optional in this mode.

Identify sign-ins by exact issuer and subject. Bind explicitly through a recovery administrator, or opt into first-login binding using a configured immutable, unique signed identifier matching the SCIM externalId. Verify the provider supplies the same stable value on both channels before enabling automatic binding. Never assume subject equals externalId or link by email. Reject collisions, identifier reassignment and changes to a bound identifier. Block concurrent duplicate bindings. Keep deleted identity identifiers reserved for explicit recovery review.

### SCIM contract

Expose /scim/v2 through the deployment proxy and API, preserving bearer authentication, SCIM response types, query filters and PATCH/PUT/DELETE. Preserve the existing Users API. Support the core userName, displayName, name, emails, externalId and active fields used by the documented connector mapping. Preserve inactive status when active is omitted on updates. Advertise supported capabilities through ServiceProviderConfig, Schemas and ResourceTypes.

Implement Groups list, lookup, creation, full replacement, PATCH and deletion. Return stable resource IDs, displayName, externalId and direct members referencing SCIM user IDs. Support one-based pagination, equality filters for displayName and externalId, member add, replace, remove-all and filtered removal by value. Accept retry-safe membership changes. Reject unknown, nested and non-provisioned members and unsupported requests with SCIM errors. Apply multi-operation PATCH atomically. Rename retains mappings. Delete removes memberships and invalidates mappings. Recreating a name never restores access automatically.

### Other deployments

Preserve local accounts and existing manual links until explicit enrollment. Support standalone SCIM provisioning with local sign-in and optional group mapping. Keep password login disabled for combined and OIDC-managed identities. In OIDC-only managed mode derive grants from verified ID token groups on sign-in. Optional first-login creation requires a verified unique email and an allowed group. Deny missing or incomplete claims, overage indicators and collisions. When a verified linked identity presents missing, incomplete, conflicting or unmatched groups, commit grant removal and revoke all existing sessions and device approvals before denying the new login. Never reactivate a disabled account on sign-in.

### Grant policy

Allow multiple teams, at most one department and scoped manager grants. Deny conflicting departments and unmatched managed users, including access to global skills. Keep SCIM accounts non-admin under the existing provisioning boundary. Permit explicitly confirmed admin mappings only in OIDC-only mode. Keep recovery administrators independent. Managed administrators cannot change provider trust, mappings or recovery accounts. Block manual grant edits for managed accounts. Require explicit migration with impact preview and session revocation for mode changes. Clear managed grants and require fresh credentials before returning to local control.

Preserve team AND department requirements and independent review policy. Protect against stale callbacks, concurrent SCIM writes, mapping edits and device exchanges through transactional locking and configuration revision checks.

## Revocation and operations

Recompute affected grants, record audit events and revoke portal, CLI, npm and MCP sessions and outstanding device approvals in the same transaction as a membership or mapping change affecting access. Deactivation or deletion denies all access. Local suspension takes precedence over SCIM activation. Delete removes links and memberships while retaining history. Group changes never reactivate suspended accounts. Require reauthentication after trust changes and prevent fallback to weaker modes if a connector is disabled.

Enforce changes from the first request after a successful SCIM commit. Directory delivery may be delayed. Show the last received event and provide immediate local suspension. In combined mode check current SCIM state on every sign-in. Bound managed sessions and derived credentials by a shared one-hour deadline from authentication. In OIDC-only mode this bounds exposure until fresh claims arrive on reauthentication. In combined mode a new login cannot detect an undelivered SCIM change. Do not promise a maximum directory delivery time.

## Trust and verification

Restrict settings to local recovery administrators. Encrypt secrets outside plaintext database fields using a server-held key. Never echo stored secrets. Block private and unsafe network destinations, redirects and credential reuse across changed endpoints. Use HTTPS, PKCE, single-use state, nonce, issuer, audience and signature checks. Redact provider payloads and credentials in errors and audit data. Keep previous manual OIDC behavior available when managed mode is disabled.

Verify with synthetic OIDC and SCIM fixtures, policy tests, disposable Compose and desktop/mobile browser checks. Exercise the full combined flow from SCIM creation and group assignment through OIDC login, removal while signed in, stale token rejection, re-addition and deactivation. Test renames, deletion, replayed membership requests, rollback of invalid batches, identifier conflicts, token rotation, proxy routing and simultaneous device exchange. Test OIDC-only loss of groups during a failed sign-in with active portal, CLI, npm and MCP credentials and pending device approvals. Cover failed tests and rollback, state replay, collisions, conflicting or missing groups, privilege changes, expiry across clients, disabled accounts, recovery, access explanations and audit privacy. Document provider-specific setup and distinguish simulated coverage from live provider validation. No customer credentials, real directory modifications or public release during development.
