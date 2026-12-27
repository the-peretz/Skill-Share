# Optional integrations

All connectors start disabled. Set only the variables for services you intend to use on the API, then recreate it with `docker compose up -d --build api`. Use the same settings across API replicas. Misconfigured enabled services stop startup. Keep tokens and webhook URLs out of source control and logs, including HTTP client debug logs. Use a secret manager in production.

## Import a public skill

Set `GITHUB_IMPORT_ENABLED=true` to allow signed-in portal members to choose **Community → Public GitHub repository**. Enter an owner/repository and a path like `examples/meeting-summary/SKILL.md`. Preview sends these identifiers to `api.github.com` using anonymous HTTPS requests to the repository and contents endpoints. Redirects are rejected. GitHub's anonymous API limits apply. Import never uses a publishing token.

Read the preview in **Package files**, inspect its license and check for unsafe instructions. Only one UTF-8 SKILL.md up to 256 KiB is copied from the default branch. Add any authorized supporting files manually. Add metadata, scope and evaluation cases and submit through the normal scan, evaluation and administrator approval process. Local file import stays available independently.

## Author and review with a model

Configure the [model endpoint](local-model.md) for evaluation and AI assistance. **Submit skill → Generate draft** sends your description to that model. Review the returned Markdown and explicitly choose whether to replace SKILL.md. **Request AI review** in a version's details sends that version's SKILL.md to the configured model. Advice is untrusted text. It never approves a release or changes any checks. Avoid sensitive inputs and verify the provider's data policy.

## Publish and announce releases

Enabling either service queues future releases visible to the entire workspace. Skills restricted to a team or department are always excluded. No historical backfill occurs. Workspace visibility alone does not imply permission to publish externally. Verify the destination audience, rights and package contents before enabling.

- Set `GITHUB_SYNC_ENABLED=true`, `GITHUB_SYNC_REPO=owner/repository` and `GITHUB_SYNC_TOKEN` with contents and pull request read/write access for that repository only. Use an initialized repository with a default branch. The worker verifies package digests, writes all package files under `skills/<slug>/<version>/` on a dedicated branch and opens a pull request against the default branch. It never merges. Reserve `skill-share-<version UUID>` branches for the worker. Review the resulting diff and secure any automation triggered by pushes and pull requests.
- Set `SLACK_ENABLED=true` and `SLACK_WEBHOOK_URL` to an incoming webhook at `https://hooks.slack.com/services/…`. Only the slug and version are announced.

The API records one durable delivery per version and enabled channel in the release transaction. An independent worker leases each job for two minutes with a 60-second overall delivery timeout. Failed attempts retry after 30 and 60 seconds, then stop. Successful and failed attempts and administrator retries appear in the audit log. GitHub retries reuse the branch and check for existing pull requests, including closed ones. Slack can duplicate an announcement if the service accepts a message before a timeout or crash.

Administrators can refresh **Deliveries** to inspect state and attempts. Check credentials, permissions, provider limits and connectivity before choosing **Retry delivery** for another three attempts. Disabling a service pauses queued work. Pending items are bound to a digest of the original repository or webhook URL and never silently retargeted. A changed destination fails those items and prevents manual retry until the original destination is restored. Delivery errors leave local releases available.

## API and verification

All routes require a portal session. `GET /api/capabilities` includes `github_import`, `deliveries` (enabled channel names) and `evaluation` (also controls assistance).

| Request | Body or result |
| --- | --- |
| POST /api/community/github | Send `repo` and `path` for preview `content` |
| POST /api/assist | Send `action` (`generate` or `review`) and `text` for model `output` |
| GET /api/deliveries | Admin only. Lists status, attempts and destination availability |
| POST /api/deliveries/{id}/retry | Admin only. Requeue a failed delivery |

Run `python3 -B tests/connectors_smoke.py` with Docker Compose. It uses a disposable PostgreSQL database and mocked GitHub, Slack and model calls.
