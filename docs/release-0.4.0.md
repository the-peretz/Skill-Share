## Changes since v0.3.1

- The portal improves catalog navigation and makes notices easier to find.
- Administrators can explore adoption over time and see which submissions need review in the analytics dashboard.
- If a release changes while its page is open, the portal asks you to refresh before downloading a ZIP. The server rejects stale requests before recording a download. Existing clients can still request the latest release.
- Authors can detach a reviewed Community source and keep their edits. The original review applies only to unchanged instructions.
- Editing Playground inputs clears previous results and prevents late responses from replacing them. Slack delivery messages now follow the selected department and latest operation.

## Upgrade and downloads

Upgrading from v0.3.1 requires no database migration. Live integrations were not tested for this release.

Verify the four downloads against `SHA256SUMS`. The source ZIP contains the project. The wheel, `install.sh` and Homebrew formula install the CLI. See the [client guide](https://github.com/the-peretz/Skill-Share/blob/v0.4.0/docs/clients.md).
