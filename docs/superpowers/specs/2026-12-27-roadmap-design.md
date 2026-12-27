# Skill-Share roadmap design

## Product decisions

Build on 0.2.0 in independent, testable increments. Keep the existing device login, manual setup and single-department policies working. Prefer server-side authorization shared by all clients. Preserve the existing review, scan and evaluation requirements for every new release, including community submissions and AI-assisted revisions. Every action that sends content outside the installation requires an operator-configured integration and an explicit choice. Examples and tests use synthetic inputs.

## 0.3.0 · Access and delivery

Local accounts may join and manage several departments. A skill continues to target one department and optionally one team, with both conditions required. Preserve legacy scalar requests. Managed policies start in single-department mode. Preview and explicitly enable multi-department resolution. Reconcile loss of any effective membership across portal, CLI, registry and MCP with transactional session revocation.

A department can offer approved in-scope releases automatically on the next client sync. Keep personal preferences independent and label the source. No silent process installation or removal of locally edited files. Client setup must preview edits, preserve unrelated configuration and support reversal. Add MCP OAuth with discovery, scoped approval and PKCE alongside device authorization. Scan repository skill content as untrusted data, without executing it. Support an operator-installed SkillSpector adapter and distinguish missing or incomplete coverage from clean results.

## 0.4.0 · Authoring and community

Persist private drafts independently from submitted versions. Validate .skill and ZIP imports before writing anything. Let authors request evaluation cases, supporting assets and proposed repairs from their configured gateway. Show the changes for approval before editing a draft. Never accept model output as evidence of a passing test. Offer a shared catalog of reviewed public sources with provenance and import through the existing submission workflow. Keep restricted material private.

## 0.5.0 · Administration and packaging

Provide scoped team and department pages, notification preferences, GitHub mappings and manual republishing. Separate notification routing from permission grants. No public export of restricted releases. Deletion requires admin authority, exact confirmation, clean handling of queued work and auditable cleanup of stored versions. Provide client installation options and built-in guidance. Additional MCP tools must enforce the same boundaries as the portal.

## 1.0.0 · Operational readiness

Provision an optional AWS stack with isolated networking, TLS, application and worker services, private persistent storage, least-privilege roles, migration and recovery instructions. Validate infrastructure offline and never apply it during development. Exercise clean install, upgrade, backup, recovery, revocation, client compatibility, and release integrity. Track mocked, locally exercised and externally verified behavior separately. No public production-readiness claim on simulated evidence.
