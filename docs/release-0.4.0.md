## Changes since v0.3.1

- The catalog keeps your filters when you open a skill and return to the list. In **My installs**, a **New release** badge and **New releases** filter highlight updates since your last save or download.
- The analytics dashboard shows administrators current adoption and submissions awaiting review. Daily charts track active users and releases over time.
- If a release changes while its page is open, the portal asks you to refresh before downloading a ZIP. The server rejects stale requests before recording a download. Existing clients can still request the latest release.
- Authors can detach a reviewed Community source and keep their edits. The original review applies only to unchanged instructions.
- Editing Playground inputs clears previous results and prevents late responses from replacing them. Slack delivery messages now follow the selected department and latest operation.

## Upgrade and downloads

Upgrading from v0.3.1 requires no database migration. Live integrations were not tested for this release.

Verify the four downloads against `SHA256SUMS`. The source ZIP contains the project. The wheel, `install.sh` and Homebrew formula install the CLI. See the [client guide](https://github.com/the-peretz/Skill-Share/blob/v0.4.0/docs/clients.md).
