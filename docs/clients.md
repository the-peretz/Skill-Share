# Using released skills

To install from source, replace `skill-share-client` with `./cli` in the pip command below. Use a fresh environment when switching from the original GitHub wheel because both distributions provide the same module and command.

Install the Python 3.10+ command in a virtual environment on macOS or Linux. It has no runtime dependencies. Use the origin of the deployment you trust. Only loopback addresses may use HTTP. The CLI connects to them directly and ignores proxy settings. Other origins use the standard proxy environment variables.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install skill-share-client
skill-share --version
skill-share login --origin http://127.0.0.1:3000
skill-share status
skill-share whoami
skill-share doctor --json
skill-share list
skill-share search meeting
skill-share info meeting-summary
skill-share versions meeting-summary
skill-share install meeting-summary
skill-share sync
skill-share uninstall meeting-summary
skill-share logout
```

Use a slug returned by your deployment. Login opens `/#device`. Sign in, verify the CLI audience, enter the displayed code and confirm. Use `login --no-browser` to open the URL yourself. The code expires in five minutes. The CLI saves one 12-hour session in `~/.skill-share/session.json` with mode 0600. The parent directory must be 0700. Set `SKILL_SHARE_ORIGIN` as an alternative to `--origin`. After login, the saved origin applies and conflicting origins are rejected. Logout revokes the session and removes the local token. If disconnected, logout clears the local token and reports the network error. Remote expiry or administrator revocation still applies. Log out before switching accounts.

Commands print JSON except version, help and the login prompt. Doctor checks the private session, authenticated identity and subscription endpoint. Failures return a nonzero status. It reports the destination without changing it.

## Local files and subscriptions

Install subscribes your account and places the release under `~/.agents/skills/<slug>/`. Review content before letting an agent use it. Extraction uses a private staging directory, validates the entry set and SHA-256 digests against the deployment manifest and checks the manifest again before committing. Limits are 64 files, 256 KiB per file, 1 MiB total uncompressed and 2 MiB downloaded. The deployment is the trust anchor. It supplies both metadata and bytes.

Each receipt under `~/.skill-share/` records the origin, account and last installed hashes. Sync downloads all visible subscriptions, including those added via the portal or MCP. Sync continues past a skill that fails, reports it with `"ok": false` and an `error`, and exits with a nonzero status. A modified or unmanaged directory, extra file or link blocks replacement and removal. Move your work to a separate directory before retrying. The CLI rejects Windows device names and symlinked install roots.

Install and uninstall update the local directory and receipt before sending the subscription request. A local failure at this stage leaves the subscription unchanged. If the request fails, the CLI tries to restore the previous files and receipt without sending another request. Avoid concurrent edits and CLI runs. If the CLI detects edits during cleanup, it keeps the changed files in a backup and prints its path.

A timeout or lost response can mean the server applied the change even though the CLI rolled it back locally. A crash or a second disk error can interrupt recovery. Check My installs, the local directory, the receipt and any `~/.agents/.skill-share-backup-*/` directories. Save any edits elsewhere before removing leftover files. If the CLI cannot restore a receipt, it prints the backup path under `~/.skill-share/.receipt-backup-*/`. Verify that the backup matches the restored skill and account, then move it back to `~/.skill-share/<slug>.receipt.json` after saving any conflicting receipt elsewhere. After resolving the problem, repeat the same install or uninstall command. Both subscription requests are safe to repeat.

A copy installed by another account or deployment, for example after the server moves to a new address, blocks `install` and `sync`. Run `skill-share uninstall <slug>` to remove an unchanged copy, then install it again. This removes only the local files and receipt and leaves server subscriptions as they are. A receipt whose skill directory no longer exists is ignored.

Sync never prunes files after lost access or a remote unsubscribe. Run `skill-share uninstall <slug>` to remove a managed copy and unsubscribe. The portal and MCP only update server state.

- `GET /api/installs` returns the current user's visible subscribed releases as a skill array.
- `PUT /api/installs/{slug}` requires a visible release. `DELETE /api/installs/{slug}` works even after access changes. Both operations are idempotent and return `{"ok":true}`.
- Catalog `install_count` counts distinct subscribed accounts. Access changes can hide a subscription without deleting it.

My installs shows a release notice when the latest install or download recorded for your account matches an older release of that skill. Each row in `GET /api/installs` includes that version in `update_from`, or `null` when the version is current or no matching history exists. Pending submissions do not trigger notices.

A download on any device can clear the notice, even if a local file conflict later blocks installation. The portal cannot verify the files on each device. Run `skill-share sync` on each machine you want to update.

## Registry

Use a portal or CLI bearer. `GET /api/registry` lists visible releases. `GET /api/registry/{slug}/manifest` matches the [HTTP download manifest](http.md). The read-only npm subset exposes latest metadata at `GET /api/registry/{slug}` with a SHA-512 integrity value and a versioned tarball at `GET /api/registry/{slug}/-/{slug}-{version}.tgz`. The archive contains a generated package.json, manifest.json and the original files in skill/. No publishing or npm search API is available. For TLS termination set `PUBLIC_ORIGIN=https://skills.example.org` in the Compose environment and recreate the API. Use a bare HTTPS origin or loopback HTTP origin. The API rejects invalid values on startup. If unset, the request scheme and Host determine tarball URLs. Verify tarball URLs before configuring npm.

For a local deployment use a temporary private npm configuration, substitute your deployment host and port, and supply a CLI bearer through the environment. Keep credentials out of source control and shell history. Request the package from a clean directory with `npm pack meeting-summary@latest --ignore-scripts`. Treat the cache and downloaded files as private.

```ini
registry=http://127.0.0.1:3000/api/registry/
//127.0.0.1:3000/api/registry/:_authToken=${SKILL_SHARE_TOKEN}
```

## MCP

Native clients may use [OAuth discovery and PKCE](oauth.md) when configured, or complete the [device exchange](identity.md) with audience `mcp` via `/#device`. Send the bearer on every `POST /mcp` request. Revoke it with `POST /api/logout`. Browser Origin headers are rejected. The server uses stateless Streamable HTTP with JSON responses and no server event stream.

Send one JSON-RPC 2.0 object as application/json. Initialize using protocol 2025-06-18 or 2025-03-26, then send notifications/initialized. Notifications return HTTP 202. Use ping, tools/list, tools/call, resources/list, resources/templates/list and resources/read. Each `skill://<slug>` resource returns JSON containing the manifest and files. Tool text contains JSON on success. Check `isError` for execution failures.

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search","arguments":{"query":"meeting"}}}
```

| Tool | Required string arguments | Result |
| --- | --- | --- |
| search | query | Matching released skills |
| details, versions | slug | Metadata or history |
| files | slug | Current manifest and files |
| diff | slug, before, after | Changed paths with old and new text, using version numbers |
| teams, memberships | none | Accessible teams or personal team and department IDs |
| installs | none | Current subscriptions |
| install, uninstall | slug | Change your subscriptions |

### Optional MCP permissions

The default grant includes the tools above, even for administrators. Read `skill-share://identity` for your profile and granted `scopes`, and `skill-share://catalog` for visible releases. An empty `scopes` array means only the default grant applies.

For additional access, select MCP in the portal, enter the code, and check only the permissions this client needs. Changing the code clears the checkboxes. Only the signed-in portal can include `scopes` in `POST /api/device/approve`, for example `{"audience":"mcp","user_code":"EXAMPLE","scopes":["author"]}`. The device request and token exchange accept no scopes. The grant applies to this one 12-hour session. Log out and approve a fresh code to change it. Account edits revoke sessions. The audit log records the grant.

| Permission | Tool | Arguments and effect |
| --- | --- | --- |
| Author | submit | Use the [HTTP submission fields](http.md), including files and cases. Submit the same slug with a new version and unchanged scope to revise your own skill. Save the returned `id`. Checks can send content to the configured model. |
| Author | retry | `slug` and `version_id` retry failed checks on your latest pending version. |
| Author | assist | `action` of `generate` or `review` sends `text` to the configured model. Available only with model support. Feedback never changes a decision. |
| Either | status, inspect | `slug` and `version_id` (the UUID from submission) return scan, evaluation, case results, decision and release status. Inspect adds files and test cases. Authors can see their own drafts within their memberships. Reviewers can inspect all versions. |
| Reviewer | pending | No arguments. Lists the latest pending versions, also available at `skill-share://pending`. |
| Reviewer | review | `slug`, `version_id` and `decision` of `approved` or `rejected`. Approval can publish a release once checks pass and trigger configured integrations. |
| Reviewer | audit | No arguments. Returns up to 500 recent installation audit events. |

Only administrators may grant or use reviewer access. Author and reviewer are independent. An administrator granting only author access is subject to ordinary ownership and membership checks for author operations. Neither grant permits user administration, permanent deletion or access to portal-only HTTP endpoints. Use `tools/list` for available tools and their JSON schemas.

## Tests

Run `python3 tests/distribution_files.py` then `python3 tests/distribution_smoke.py` with Docker Compose and npm on PATH. The smoke test creates a temporary client home and disposable model and database, approves a real device code via the portal API, checks authorization and integrity across transports, and tears down its Compose project.

## Department distribution

An administrator or eligible department manager can assign a released department skill on its detail page. Members see the assignment in My installs. The next `skill-share sync` downloads eligible releases. If the skill also requires a team, the recipient must belong to both groups, including administrators. Personal installs and department assignments are independent. Removing a personal subscription leaves an active assignment in effect. Stopping distribution or losing access never removes previously downloaded files.

## Preview client configuration

```sh
skill-share --origin https://skills.example.org configure --client-id desktop --callback-port 8123 --marketplace OWNER/REPOSITORY
skill-share --origin https://skills.example.org configure --client-id desktop --callback-port 8123 --marketplace OWNER/REPOSITORY --apply
skill-share configure --undo
```

Omit the marketplace argument unless you have a trusted GitHub repository containing a Claude Code plugin marketplace. Preview lists the files that would change. Apply adds the HTTP MCP server to ~/.claude.json, optionally registers the marketplace in ~/.claude/settings.json, and scopes npm requests for @skill-share packages to the deployment in ~/.skill-share/npmrc. Your ~/.npmrc is not written, so other projects and package managers are unaffected. Configure [MCP OAuth](oauth.md) for the client first. For npm, supply a valid CLI bearer through the SKILL_SHARE_NPM_TOKEN environment variable using a secret manager. No token is embedded in the configuration. Run `npm --userconfig ~/.skill-share/npmrc pack @skill-share/meeting-summary@latest --ignore-scripts` to download an accessible release. `--userconfig` replaces your own npmrc for that command, so registries, proxies and tokens configured there do not apply to it.

Release 0.4.0 added its npm lines to ~/.npmrc, where Yarn 1 fails in any project while SKILL_SHARE_NPM_TOKEN is unset. Run apply or undo again to remove them. If you changed those lines, the command leaves them and lists the file under `left` with the reason. An apply that stops on an edited Skill-Share entry changes nothing. Run undo in that case. It removes the unchanged 0.4.0 lines from ~/.npmrc even though it leaves the edited entry.

Undo works file by file and removes only what apply wrote, so settings that Claude Code or you saved since then stay. A file whose Skill-Share entry or npm lines were changed is left as it is, listed under `left` with its `path` and a `reason`, and the command exits with a nonzero status. Restore or remove the entry yourself, then run undo again. Run apply with a new origin to replace the entries an earlier apply wrote. Apply and undo handle a ~/.claude.json of up to 16 MiB and other client files of up to 1 MiB. Protect the private ~/.skill-share/clients-backup.json journal because it may contain unrelated client secrets.

For [Claude Code OAuth](https://code.claude.com/docs/en/mcp), match both options to the [registered client](oauth.md). The example uses the exact callback `http://localhost:8123/callback`. Omit both options if OAuth is disabled.

## Additional MCP operations

An author grant enables `authored`, `scan` and, with a configured gateway, `propose`. Use `status` for scan and per-case results. Pass `files` and an `action` of `cases`, `plan`, `resource` or `repair` to `propose`. A resource needs an item with a path and purpose. Repair needs the slug and failed version ID. Inspect the change, then call `submit` with the replacement files, a new version and the failed version ID in `repair_of`. The server rechecks the latest version.

An administrator with reviewer scope can call `skill_audit` with a slug. Deletion requires separate **Permanent deletion** consent during MCP device approval. Call `delete_preview` with a slug, show the impact to the operator and obtain explicit confirmation before `delete_skill` with that slug, version_id and exact confirmation string. Use a dedicated client and revoke the grant after use.

## Installer artifacts

The release builder renders a pinned installer and Homebrew formula from the wheel checksum. Use only artifacts from a matching verified release. The source templates contain placeholders. The 0.2.0 public release predates these artifacts.

Run `sh install.sh "$HOME/.local/share/skill-share/new" /path/to/wheel.whl` with a fresh prefix and the matching wheel. The installer checks the digest, creates a private virtual environment and verifies the CLI version. Omit the wheel path only when the matching GitHub release exists. Add the prefix's bin directory to PATH. Homebrew users can run `brew install the-peretz/tap/skill-share`.
