# Optional integrations

All connectors start disabled. Set only the variables for services you intend to use on the API, then recreate it with `docker compose up -d --build api`. Use the same settings across API replicas. Misconfigured enabled services stop startup. Keep tokens and webhook URLs out of source control and logs, including HTTP client debug logs. Use a secret manager in production.

## Import a public skill

Set `GITHUB_IMPORT_ENABLED=true` to allow signed-in portal members to choose **Community → Public GitHub repository**. Enter an owner/repository and a path like `examples/meeting-summary/SKILL.md`. Preview sends these identifiers to `api.github.com` using anonymous HTTPS requests to the repository and contents endpoints. Redirects are rejected. GitHub's anonymous API limits apply. Import never uses a publishing token.

Read the preview in **Package files**, inspect its license and check for unsafe instructions. Only one UTF-8 SKILL.md up to 256 KiB is copied from the default branch. Add any authorized supporting files manually. Add metadata, scope and evaluation cases and submit through the normal scan, evaluation and administrator approval process. Local file import stays available independently.

## Author and review with a model

Configure the [model endpoint](local-model.md) for evaluation and AI assistance. **Submit skill → Generate draft** sends your description to that model. Review the returned Markdown and explicitly choose whether to replace SKILL.md. **Request AI review** in a version's details sends that version's SKILL.md to the configured model. Advice is untrusted text. It never approves a release or changes any checks. Avoid sensitive inputs and verify the provider's data policy.

## Publish and announce releases

Enabling workspace GitHub sync or workspace Slack queues future releases visible to the entire workspace. Both services exclude skills restricted to a team or department. No historical backfill occurs. Workspace visibility alone does not imply permission to publish externally. Verify the destination audience, rights and package contents before enabling.

- Set `GITHUB_SYNC_ENABLED=true`, `GITHUB_SYNC_REPO=owner/repository` and `GITHUB_SYNC_TOKEN` with contents and pull request read/write access for approved repositories only. Use an initialized repository with a default branch. The worker verifies package digests, writes all package files under `skills/<slug>/<version>/` on a dedicated branch and opens a pull request against the default branch. It never merges. Reserve `skill-share-<version UUID>` branches for the worker. Review the resulting diff and secure any automation triggered by pushes and pull requests.
- Set `SLACK_ENABLED=true` and `SLACK_WEBHOOK_URL` to an incoming webhook at `https://hooks.slack.com/services/…`. Only the slug and version are announced.

### Department Slack notifications

Set `DEPARTMENT_SLACK_ENABLED=true` separately to allow administrators to configure **Deliveries → Department Slack notifications**. This works independently of the workspace webhook. Choose the department, paste a Slack incoming webhook, save it and send a test. Check the receiving channel and its membership before relying on the route. The server cannot verify Slack membership. Each department has one encrypted webhook. A release scoped to that department alone sends its slug and version to that webhook. Team restrictions always prevent notifications, even in combination with a department. Removing a webhook stops future sends. Disable the operator flag to pause all department deliveries.

The API encrypts webhook values using the installation gateway key, even when no model is configured. Preserve the key separately when backing up the database. API responses and audit entries omit the webhook. As with global Slack, keep HTTP request logging disabled.

### GitHub plugin destinations

To allow additional repositories, set `GITHUB_SYNC_ALLOWLIST=owner/first,owner/second` without spaces alongside the default GitHub sync settings. The default repository is always included. Grant the token the required rights only on these repositories. Removing an allowlisted repository prevents delivery there. Affected mappings need an explicit replacement.

In **Deliveries → GitHub plugin destinations**, choose an unrestricted current release, an approved repository and a folder such as `plugins/notes/skills`. Use one to six slash-separated components with ASCII letters, digits, underscores and hyphens, up to 160 characters overall. Preview the destination before saving. The worker appends the slug and version to this folder. A saved mapping controls future releases of that skill and leaves existing pull requests intact.

To send the current release explicitly, preview the saved destination and choose **Republish to GitHub**. The request reuses an existing job for the same version and destination. Retry failed jobs separately in delivery history. A changed folder has a distinct branch suffix. Before sending, the worker checks the current release, access restrictions and destination under a skill lock. An outdated job fails without sending content. A send already underway may delay an update or deletion by up to the delivery timeout.

### Retry behavior

The API records one durable delivery per version, enabled channel and destination in the release transaction. An independent worker leases each job for two minutes with a 60-second overall delivery timeout. Failed attempts retry after 30 and 60 seconds, then stop. Successful and failed attempts and administrator retries appear in the audit log. GitHub retries reuse the branch and check for existing pull requests, including closed ones. Slack can duplicate an announcement if the service accepts a message before a timeout or crash.

Administrators can refresh **Deliveries** to inspect state and attempts. Check credentials, permissions, provider limits and connectivity before choosing **Retry delivery** for another three attempts. Disabling a service pauses queued work. Pending items are bound to a digest of the original repository or webhook URL and never silently retargeted. A changed destination fails those items and prevents manual retry until the original destination is restored. Delivery errors leave local releases available.

## API and verification

All routes require a portal session. `GET /api/capabilities` includes `github_import`, `deliveries` (enabled channel names) and `evaluation` (also controls assistance).

| Request | Body or result |
| --- | --- |
| POST /api/community/github | Send `repo` and `path` for preview `content` |
| POST /api/assist | Send `action` (`generate` or `review`) and `text` for model `output` |
| GET /api/notifications | Administrator view of enabled status and configured department IDs |
| POST or DELETE /api/notifications/{department} | Administrator saves `url` or removes the saved webhook |
| POST /api/notifications/{department}/test | Administrator sends a fixed test message to the saved webhook |
| GET /api/plugins | Administrator view of eligible releases, mappings and repository options |
| POST /api/plugins/{slug}/preview | Administrator previews `repo`, `prefix` and `version_id` |
| POST /api/plugins/{slug} | Administrator saves the previewed fields |
| POST /api/plugins/{slug}/republish | Administrator queues the same saved fields for the current release |
| GET /api/deliveries | Admin only. Lists status, attempts and destination availability |
| POST /api/deliveries/{id}/retry | Admin only. Requeue a failed delivery |

Run `python3 -B tests/connectors_smoke.py` with Docker Compose. It uses a disposable PostgreSQL database and mocked GitHub, Slack and model calls.
