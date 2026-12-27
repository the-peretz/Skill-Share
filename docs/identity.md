# Local identity

Run this command on the host after the API becomes ready.

```sh
docker compose exec -T api python -m identity
```

The output is a setup secret valid for ten minutes. Issuing another one replaces the first. Keep it out of logs, shell history and URLs. Send it as the `token` field to `POST /api/setup` with the first administrator's `email`, `name` and `password`. Initialization and account creation commit together. The command stops issuing secrets after setup.

## HTTP contract

All paths below use the `/api` prefix. Send JSON request bodies. Setup and login return `{token, user}`. Send the token on each authenticated request in the `Authorization: Bearer <token>` header. Local tokens expire after 12 hours. [Managed sessions](federation.md) have a one-hour deadline shared with approved device credentials. The server accepts no authentication cookies. Browser clients should keep tokens in memory, use the same origin and discard tokens on logout or HTTP 401. Use HTTPS beyond loopback.

| Request | Access and behavior |
| --- | --- |
| GET /setup | Public. Returns `{required}`. |
| POST /setup | Public. Invalid or expired tokens return 403. Completed setup returns 409. |
| POST /login | Public. Send `{email, password}`. Five failed attempts per account or 60 total attempts per minute exhaust the respective quota. Additional requests receive 429. |
| GET /me | Portal or CLI. Returns the authenticated user. |
| POST /logout | Any valid session. Revokes the presented token and returns `{ok: true}`. |
| GET /users | Portal administrator. Returns a list of users. |
| POST /users | Portal administrator. Send `name`, `email`, `password` and optional account fields. Returns the created user. |
| PATCH /users/{id} | Portal administrator. Send changed fields only. Replaces any supplied membership list and revokes the user's sessions and approved device codes. Returns the edited user. |
| GET /teams, GET /departments | Portal. Each returns a list of `{id, name}`. |
| POST /teams, POST /departments | Portal administrator. Send `{name}`. Returns `{id, name}`. |
| GET /audit | Portal administrator. Returns up to 500 events newest first, with `id`, `user_id`, `action`, `detail` and `created_at`. |

A user has `id`, `email`, `name`, `is_admin` (default false), `active` (default true), `team_ids` (default empty list) and `department_ids` (default empty list). UUIDs are strings. Set `department_ids` to an empty list to remove department memberships. Legacy `department_id` and `managed_department_id` remain available when membership is unambiguous. Use one representation per field in a write. Passwords must contain 12–256 characters. Email addresses are lowercased. Administrators cannot disable or demote themselves. Account edits can reset passwords and revoke access even when the client no longer has its token.

## Team and department managers

In **Administration**, create or edit an account, select memberships, then check the groups in **Skill management**. Only administrators can assign roles. The account page lists managed groups. Migration 0008 starts every existing account with no manager assignments.

On `POST /users` and `PATCH /users/{id}`, send `managed_team_ids` (default `[]`) and `managed_department_ids` (default empty list). Each managed team must appear in the resulting `team_ids`, and each managed department must appear in `department_ids`. Invalid assignments return 422. Send an empty list to clear grants. Removing a membership clears its grant, even if the member later rejoins. Account edits revoke existing sessions.

In the portal, a manager can inspect draft history, submit updates, retry checks and review the latest pending version of a skill assigned directly to a group they manage. For a skill assigned to both a team and a department, the manager must belong to both and manage at least one. The review queue includes only eligible pending submissions. Production requires another eligible reviewer to approve a version, including updates submitted by managers or administrators. See [independent approval](marketplace.md#independent-approval). Publication still requires approval and passing scan and evaluation results.

The role grants no authority over global skills, account administration, audit access, CLI or MCP permissions. Existing ownership rights still apply. Run `python3 tests/marketplace_smoke.py` to exercise scope restrictions and revocation.

## Browser approval for CLI and MCP clients

This is a first-party device exchange. Approving either client grants access to permitted releases and allows changes to your personal subscriptions. Those changes affect the next CLI sync. The API provides the routes below. See [optional MCP permissions](clients.md#optional-mcp-permissions) for the separately approved author and reviewer grants. Clients supply their configured deployment origin and the portal supplies the approval UI.

1. Send `POST /device` with `{audience}`, either `cli` or `mcp`. Keep `device_code` private. Display `user_code` to the user. Both codes expire in 300 seconds.
2. Direct the user to the same deployment in a browser. The signed-in user should check the audience and enter the displayed code only for a login they initiated. Require explicit confirmation before sending `POST /device/approve` with `{user_code, audience}` using the portal bearer.
3. Send `POST /device/token` with `{device_code, audience}`. HTTP 428 means approval is pending. Space requests a few seconds apart and stop at expiry. A successful exchange returns `{token, user}` and consumes the code. HTTP 403 indicates an invalid or unavailable exchange.

Use `Depends(identity.current_user)` for portal routes. CLI tokens permit reading identity, releases and registry metadata. They may also list, add or remove personal installs and log out. Keep those GET handlers read-only and enforce resource visibility for every client. Use `Depends(identity.mcp_user)` on MCP endpoints. Both dependencies return the current user dictionary. Record mutations with `await identity.audit(conn, user_id, action, detail)` inside the same transaction. Keep secrets out of event details.

Run `python3 tests/identity_smoke.py` to exercise an isolated Compose installation with PostgreSQL.
