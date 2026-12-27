## What's new

- Assign approved skills to departments and manage multiple memberships with OIDC and SCIM.
- Save private drafts, import ZIP or .skill files, review shared public sources and request test cases, supporting files or repairs through your configured LLM gateway.
- Connect MCP clients with OAuth and configure Claude Code and scoped npm settings with preview and undo.
- Configure department notifications and GitHub destinations, preview permanent deletion and explore the optional AWS Terraform stack.

## Before upgrading

Back up the database, package storage and encryption key together. Follow the [upgrade and recovery guide](https://github.com/the-peretz/Skill-Share/blob/v0.3.0/docs/operations.md) for schema revisions 0014 through 0021. Preview identity mappings before enabling multiple department assignments.

Verify downloads against SHA256SUMS. The [client guide](https://github.com/the-peretz/Skill-Share/blob/v0.3.0/docs/clients.md) covers the CLI, installer and Homebrew formula. External provider tests used fixtures. Terraform validation did not deploy infrastructure. Test your integrations in staging before production use.
