# Connect a native MCP client with OAuth

Device tokens continue to work. OAuth is optional and supports one pre-registered public client. Configure the API and recreate it after applying migrations.

```dotenv
PUBLIC_ORIGIN=https://skills.example.org
MCP_OAUTH_CLIENT_ID=desktop
MCP_OAUTH_REDIRECT_URI=http://localhost:8123/callback
```

Use a bare HTTPS portal origin and an exact HTTPS callback controlled by your client. HTTP is allowed only on localhost, 127.0.0.1 or [::1]. The callback must have a fixed port if it uses a nondefault port. Paths accept letters, digits, slashes and unreserved punctuation. Credentials, query strings and fragments are prohibited. Use a client ID of 1–128 ASCII letters, digits or unreserved punctuation. Remove both MCP settings to disable OAuth.

Route `/.well-known/oauth-protected-resource/mcp`, `/.well-known/oauth-authorization-server`, `/api` and `/mcp` to the API. Serve `/oauth/authorize` and `/oidc/callback` from the portal at the same origin. The bundled portal does this. Preserve authorization and challenge headers. Exclude query strings, headers and bodies from request logs.

1. Discover the issuer from the MCP endpoint's 401 challenge. Read its authorization server metadata.
2. Open the authorization endpoint in the user's browser with `response_type=code`, the registered `client_id` and `redirect_uri`, `resource=https://skills.example.org/mcp`, a fresh random `state`, an S256 PKCE `code_challenge` and `code_challenge_method=S256`. The user signs in and approves or denies the request.
3. Check the returned state. On denial the callback contains `error=access_denied`. On approval exchange the one-use code within 90 seconds. POST form fields `grant_type=authorization_code`, `code`, `code_verifier`, `client_id`, `redirect_uri` and the identical `resource` to the discovered token endpoint.
4. Send the bearer access token only to the MCP endpoint. Tokens last at most one hour and expire by the approving session deadline. Logout of that session or directory revocation invalidates outstanding codes and tokens. Repeat authorization to renew. Dynamic registration, client secrets and refresh tokens are unsupported.

The space-separated scope must include `mcp` (the default), which allows profile and release reads and changes to personal subscriptions. Add `author` for submission, inspection, retries and configured assistance. Add `reviewer` for administrator review and audit tools. Existing workspace permissions still apply.

Run `python3 tests/oauth_smoke.py` on a disposable Docker host to check discovery, approval, denial, code reuse, expiry, PKCE, resource and client binding, and SCIM revocation.
