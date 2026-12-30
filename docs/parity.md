# Workflow coverage

Version 0.3.0 extends the 0.2.0 preview. Installations have their own schemas, account IDs and credentials. Back up before upgrading and keep existing provider secrets and private packages out of a public source tree.

| Workflow | Where to start | Boundaries |
| --- | --- | --- |
| Discover | Discover, Groups, Guide | A skill can require both a team and a department. Groups shows your memberships, scoped managers, visible releases and effective installs. Administrators see all groups. |
| Identity | [Identity & Access](federation.md) | OIDC login, SCIM users and groups, previewed mappings and effective access. Multiple managed departments require opt-in. |
| Author | Submit skill | Save up to 50 private drafts. Resume replaces editor contents. A stale revision cannot overwrite a newer one. Discard removes the saved copy. Submission leaves the draft intact. |
| Import | Submit skill or Community | Preview UTF-8 ZIP and .skill archives up to 2 MiB with the normal 64-file, 256 KiB per file and 1 MiB unpacked limits. Review imports before replacing your files. |
| Community | Shared public sources | GitHub import must be enabled. An independent administrator reviews the public SKILL.md. Imports verify the reviewed SHA-256 and retain origin. Changed files need a new review. Withdrawal prevents reuse through the directory. Check license and attribution separately. |
| Model assistance | [LLM gateway](../README.md#connect-your-llm-gateway) | Suggestions send instructions and file paths. Repair can send a selected file, failure reason and failed cases. Review and accept each change. Proposals are limited to 32 KiB of JSON and [8,000 output tokens by default](local-model.md#request-limits). Resubmit under a fresh version for checks and review. |
| Release | Review queue | Inspect files, compare versions and check evaluation results. Restores and repairs create new submissions. Only releases with complete evidence can be distributed. |
| Distribution | [Clients](clients.md) | Personal and automatic department installs coexist. Revocation blocks future reads. Sync leaves existing local copies alone. |
| MCP | [OAuth](oauth.md) or device approval | One registered OAuth client with PKCE. Permanent deletion requires a separate device grant. |
| Operations | [Deliveries](connectors.md) and skill details | Optional encrypted department hooks and mapped GitHub republishing. An administrator can preview and permanently remove a skill. Read [recovery limits](operations.md) first. |
| Deployment | [Compose](../deployment/README.md) or [AWS](../deployment/terraform/stack/README.md) | Test identity, model, storage, logging and recovery in your own staging environment before production. |

## Local repository scans

Run on a trusted POSIX host with a local, static checkout. Only point the optional adapter at a trusted, separately installed [NVIDIA SkillSpector](https://github.com/NVIDIA/skillspector) executable.

```sh
python3 backend/analyzer.py --repository ./skills > report.json
python3 backend/analyzer.py --repository ./skills --skillspector /absolute/path/to/skillspector > report.json
```

The first SKILL.md in a directory tree defines the package root. Nested files belong to that package. Discovery is bounded to 4,096 entries, ten levels and 32 packages. The optional tool receives a temporary text snapshot with LLM analysis disabled and a 15-second timeout per package. Run it in an isolated environment. The adapter does not provide an OS sandbox.

Open **Inspect a repository report** in the editor. Exit code 0 means no reported findings in the requested checks, 1 means review is needed and 2 means incomplete coverage. Disabled external checks provide no evidence. The release scanner runs independently. A clean report cannot guarantee safe behavior.

See [verification](verification.md) for fixture coverage and live integration limits.
