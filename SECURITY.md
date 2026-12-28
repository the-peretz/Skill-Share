# Security reporting

Skill-Share is a local development preview. Use isolated test data and keep the loopback binding. Treat submitted skills, imported files and model output as untrusted. Review the exact version and all bundled files before installation.

If you discover a security issue, contact your deployment administrator privately. For an upstream report, use [GitHub private vulnerability reporting](https://github.com/the-peretz/Skill-Share/security/advisories/new). Never include live credentials, private skills, provider responses or production dumps in a public issue.

Include the revision, affected configuration, expected and observed behavior, and a minimal synthetic reproduction. Maintainers should acknowledge receipt privately, isolate affected releases, coordinate a fix and publish remediation steps after affected operators have a path to update.

Please report issues affecting the 0.4.0 preview or the main branch. Earlier development snapshots are unsupported.

## Additional trust boundaries

Treat model suggestions, archives and public repository files as untrusted. Review their contents and licensing before use. Limit third-party scanner execution to isolated hosts. Keep the gateway encryption key separate from database backups. A client granted MCP deletion rights can remove all versions of a skill. Grant that permission only to a trusted device for the duration of the task. Follow the [purge and restore procedure](docs/operations.md) for retained copies.
