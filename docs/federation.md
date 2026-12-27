# Optional identity services

Finish [local setup](identity.md) first. Both services default to disabled and can run independently. Set the variables on the Compose host and recreate the API with `docker compose up -d --build`. Keep secrets outside Git and restrict access to Docker and the host environment. Configure HTTPS before exposing either service beyond loopback. Startup fails for missing required settings. No provider discovery or startup request is made.

## OpenID Connect

Register a confidential client for the authorization code flow, S256 PKCE, fragment response mode, `client_secret_post` and the `openid` scope. Register exactly `https://portal.example.org/oidc/callback` using your actual public origin. The provider must issue RS256 ID tokens with a key ID, a single string audience equal to the client ID and an ASCII subject without spaces. Supply the exact issuer and trusted HTTPS endpoints without credentials, query strings or fragments.

```sh
OIDC_ENABLED=true
PUBLIC_ORIGIN=https://portal.example.org
OIDC_ISSUER=https://id.example.org
OIDC_CLIENT_ID=portal
OIDC_AUTHORIZATION_URL=https://id.example.org/authorize
OIDC_TOKEN_URL=https://id.example.org/token
OIDC_JWKS_URL=https://id.example.org/keys
```

Inject `OIDC_CLIENT_SECRET` separately. The browser visits the authorization endpoint. The API sends the authorization code, verifier, client credentials and redirect URI to the configured token endpoint and retrieves public keys from the configured JWKS URL. It follows no redirects.

1. Keep a local administrator available for recovery. Open **Administration**, edit an existing account, and find **Single sign-on** below the account form.
2. Verify the issuer and exact client-specific subject through a trusted administrator channel. Confirm and select **Link identity**. Email and provider roles never grant access. Each issuer permits one subject per account and one account per subject.
3. Use **Sign in with single sign-on** in the same tab. The browser keeps a temporary proof in session storage and clears the callback fragment before exchanging the code. State expires in five minutes and can be consumed once. The portal keeps the resulting local bearer in memory. Sign-out ends the local session only.
4. To change the mapping, unlink first. Both actions revoke sessions and approved device codes. Switching issuers leaves previous mappings dormant. Unlink them before switching if they should never become usable again.

Disabling OIDC prevents new OIDC logins. Existing local sessions and passwords remain valid. Disable the account to revoke access immediately.

## SCIM v2 Users

Set `SCIM_ENABLED=true` and inject an independent `SCIM_TOKEN`. Generate a fresh random value with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Rotate it by replacing the value and recreating the API. Configure the provisioner with base URL `https://portal.example.org/scim/v2`, header `Authorization: Bearer <SCIM_TOKEN>` and media type `application/scim+json`.

The supported subset covers Users only. Provisioners can access only non-administrator accounts they created. A local administrator controls role and membership changes. Provisioned accounts start with an undisclosed random password. Link the account explicitly for OIDC or reset its password locally.

| Request | Behavior |
| --- | --- |
| POST /Users | Send email as `userName` and a `displayName`. Optional fields are `externalId`, `active` (default true) and the core User `schemas` array. |
| GET /Users | List using one-based `startIndex` and `count` up to 100. Supports equality filters on userName and externalId. |
| GET /Users/{id} | Read a provisioned user. |
| PUT /Users/{id} | Replace the supported profile fields. Omitted active defaults to true. |
| PATCH /Users/{id} | Send `{"Operations":[{"op":"replace","path":"active","value":false}]}` to deactivate. Supports add and replace for the four writable fields. |
| DELETE /Users/{id} | Deactivate, remove OIDC mappings and remove the SCIM resource. Preserve the local account and reserved email for audit and ownership history. |

Updates revoke all sessions and approved device codes. Use deactivation for reversible suspension. Deactivate or unlink users before reassigning identity records. Group synchronization, arbitrary profile extensions and password provisioning are unsupported.

Run `python3 -B tests/federation_smoke.py` to test with disposable Compose services, synthetic signing keys and an in-process mock provider.
