# Identity & Access

Finish [local setup](identity.md) first. Keep a separate local administrator with a working password and no directory link for recovery. Open **Manage → Identity & Access**. Existing installations start with manual grants. Back up the database and [encryption key](operations.md) before migrating.

| Mode | Sign-in | Membership source |
| --- | --- | --- |
| Manual | Local password or explicit OIDC link | Local administration |
| Combined | OIDC for SCIM accounts | SCIM Groups |
| SCIM | Local password for provisioned accounts | SCIM Groups |
| OIDC | OIDC for enrolled users | Verified ID token groups |

Local accounts outside the policy retain their access. Enabling combined mode enrolls **all** SCIM accounts. Review the impact preview first. Keep a recovery session open in a different browser while testing. A working SSO application alone does not imply group synchronization.

## Connect JumpCloud

1. Set `PUBLIC_ORIGIN` to the external HTTPS origin, for example `https://skills.example.org`, and recreate the API. Forward `/api`, `/oidc/callback` and `/scim/v2` at that origin. Keep Authorization headers and query parameters intact. Exclude codes, credentials, query strings and request bodies from proxy logs. Use one API process. The bundled portal already routes these paths.
2. In **Provisioning**, generate a bearer token. Copy it directly into the [JumpCloud Custom SCIM connector](https://jumpcloud.com/support/provision-and-manage-users-and-groups-in-apps-using-custom-scim-identity-management-integration) with the displayed base URL, such as `https://skills.example.org/scim/v2`. The token is shown once. Rotation invalidates the previous token. Keep it separate from the OIDC secret.
3. Map `userName` to the user's email address, send `displayName` or a structured `name`, and map a stable, unique account identifier to `externalId`. Enable user group and membership management. Assign a test user and group. Check the authenticated Users request and group change timestamps separately. A successful Users check alone does not verify provisioning.
4. Register a confidential OIDC application with the exact callback shown in **Provider**, such as `https://skills.example.org/oidc/callback`. Copy the issuer, authorization endpoint, token endpoint and JWKS URI from that tenant's discovery metadata. Use code flow, S256 PKCE, the `openid` scope and the response mode and client authentication method supported by the tenant. Use query mode only where query logging is disabled.
5. For automatic binding, expose the same **immutable** directory identifier in a signed ID token claim using [JumpCloud attribute mapping](https://jumpcloud.com/support/oidc-attributes-claims). Enter its claim name in the provider test. Verify with a provisioned test account. Do not use email, a display name or a mutable username. Never assume `sub` equals `externalId`. If the identifier cannot be verified, leave automatic binding off. Use **Administration → account → Single sign-on** to link the independently verified issuer and subject.
6. Run the provider test in the separate window. Review claim availability and any conflicts. This test does not create accounts or grant access. Activate the tested configuration. To change the client ID or endpoints, supply a new secret. A failed test leaves working settings intact.
7. In **Mappings**, select combined mode, select each directory group and assign a team, department or scoped management role. For automatic binding enter the exact tested claim name and confirm its stability. Preview affected users, then apply. Sign in as the test member. In **Access**, check a skill by slug or select a user. In **Activity**, check requests and permission changes.
8. Remove the test member from the directory group. After the SCIM write succeeds, confirm the old portal and device sessions stop working and sign-in cannot restore the old permissions. Repeat with deactivation. Directory delivery can be delayed. Suspend the user locally for immediate action while investigating delayed events.

## Other providers

Use issuer metadata from the actual tenant. The same client supports the following configurations when the provider meets the requirements. These are configuration examples. Live interoperability has not been tested.

| Provider | Configuration guidance |
| --- | --- |
| Okta | Use the issuer and endpoints from one authorization server. Include group values in the ID token for OIDC-only mapping. |
| Microsoft Entra ID | Use a tenant-specific issuer. Map exact group IDs in OIDC-only mode. Choose combined mode if group overage prevents a complete signed list. |
| Keycloak | Use a realm issuer and configure an ID token group mapper. Match group names or paths exactly. A SCIM source is needed separately for combined mode. |
| Generic | Supply the exact HTTPS endpoints advertised by the issuer. Test with a non-privileged account. |

The portal checks public HTTPS destinations, discovery metadata, signing keys and a complete test sign-in. Providers must issue RS256 ID tokens with a key ID, RSA keys of at least 2048 bits, a single string audience equal to the client ID, and a printable ASCII subject without spaces. The client supports `client_secret_post` and `client_secret_basic`, query or fragment callbacks, and single-use state and proof. It does not follow redirects on server requests. Sign-out ends the Skill-Share session only.

## Policy behavior

- SCIM groups are keyed by stable resource ID. Renames preserve mappings. Deleting and recreating a group requires a new mapping. Multiple teams are supported. By default, conflicting departments or no matching group deny access even to global skills. Enable multiple departments in Mappings and preview the policy to permit several department grants. Each skill still targets at most one department. A skill scoped to both a team and department requires both. Management includes membership. Independent approval rules still apply.
- SCIM users cannot be administrators. Only OIDC-only mode permits an explicitly confirmed administrator mapping. Managed administrators cannot configure identity trust, change accounts or edit mappings. Local recovery administrators can suspend managed users. Directory activation cannot override that suspension.
- Combined mode ignores ID token groups. It requires an active provisioned account, an allowed mapping and a valid link. First-login creation is disabled. Standalone SCIM requires a local administrator to set a fresh password. Manual mode allows local grants. Returning to local management clears managed grants and requires a fresh password. Changing to local or SCIM-only mode removes existing links and reserves each subject for administrator-verified relinking to that account. Explicit unlink permanently retires the subject. The DELETE request requires the displayed issuer and subject. Deleted directory identifiers remain reserved. Prefer deactivation for reversible changes.
- OIDC-only mode can enroll existing linked non-admin accounts or optionally create users with a unique verified email and an allowed group. Saving a policy changes enrollment only for the accounts you select or clear. Accounts created since you opened the page stay enrolled. Applying any policy signs every enrolled account out until its next sign-in. Switching to another mode releases them all. If first-time sign-ins keep asking you to preview that switch again, turn off account creation first. Request email claims when using creation. Use a dotted path for nested group arrays. Invalid, incomplete or conflicting claims on a verified login revoke prior access. Existing emails are never linked automatically.
- Managed sessions expire within one hour. Device sessions inherit the approving session deadline. SCIM changes affecting access invalidate sessions and pending approvals when processed. OIDC-only group updates require a fresh sign-in. Combined mode has no guaranteed time limit for an undelivered directory event. Check the provisioning timestamps before relying on a directory change.
- The access report separates membership, ownership, review authority and installations. Activity filters cover actor, skill, action and time. Download events indicate requests. They cannot establish local execution or remove copies already downloaded. Historical records lack some fields.
- When a portal session ends, the portal keeps the open page and asks you to sign in again. Single sign-on opens a separate tab for this, so allow pop-ups for the portal.

## Operator configuration

Environment configuration takes precedence. Each configured connector appears read-only. Leave the other connector independent. To provision an environment-managed OIDC client, set the following variables and supply `OIDC_CLIENT_SECRET_FILE` or `OIDC_CLIENT_SECRET` separately. Environment mode uses fragment responses and client_secret_post.

```sh
PUBLIC_ORIGIN=https://skills.example.org
OIDC_ENABLED=true
OIDC_ISSUER=https://id.example.org
OIDC_CLIENT_ID=portal
OIDC_AUTHORIZATION_URL=https://id.example.org/authorize
OIDC_TOKEN_URL=https://id.example.org/token
OIDC_JWKS_URL=https://id.example.org/keys
```

For operator-managed SCIM set `SCIM_ENABLED=true` and supply `SCIM_TOKEN_FILE` or `SCIM_TOKEN` with a random value such as one generated by `secrets.token_urlsafe(48)`. Follow [deployment instructions](../deployment/README.md) for secret mounts. Recreate the API after changes. Removing an environment override can expose a previously stored portal configuration. Check the effective settings and disable unwanted connections in the portal. Back up the encryption key separately from the database.

## SCIM 2.0 subset

Use bearer authentication and `application/scim+json`. The base path is `/scim/v2`. Discovery includes ServiceProviderConfig, ResourceTypes and Schemas. The provisioner sees only its own non-admin accounts. Users and Groups support POST, GET, PUT, PATCH and DELETE. Lists use one-based startIndex and count up to 100. Equality filters accept externalId and the resource's userName or displayName.

User records accept userName, displayName, name, emails, externalId and active. Omitting active on update retains its value. A group has a unique displayName, optional externalId and direct members identified by SCIM user IDs. Membership supports add, replace, remove-all and filtered removal. Unsupported operations or unknown members reject the entire PATCH. Bulk, nested groups, arbitrary schema extensions and password provisioning are unsupported.

Run `python3.12 -B tests/federation_smoke.py` for synthetic SCIM and OIDC flows and `python3.12 -B tests/browser_smoke.py` for the portal journey. Neither requires tenant credentials.
