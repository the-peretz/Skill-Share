# HTTP contract

Use the same origin as the web portal. All paths below start with `/api`. Send `Authorization: Bearer <token>` and JSON. IDs are strings. Collections are arrays. Errors include `detail`. The setup, session and device routes are described in [identity](identity.md).

## Catalog

- `GET /skills` returns visible skills. `GET /skills/{slug}` returns a skill with a `versions` array, newest first. Each skill has `slug,name,description,team_id,department_id,owner_id,latest,released`. Both latest and released are version objects or null. Regular consumers see released material only.
- A version has `id,version,name,description,changelog,scan,evaluation,decision,status,reason,case_results,created_at`. Status is pending, rejected or released. Scan and evaluation use pending, passed, failed, unavailable or error. Decision is pending, approved or rejected. Each entry in case_results is a boolean in input order. A partial list never qualifies as passing.
- `POST /skills` accepts `{slug,name,description,version,team_id,department_id,files,cases}`. An optional `changelog` also appears in version metadata (null when omitted). Use a lower-case URL slug and a three-part numeric version. Scope fields are nullable. Files map relative filenames to text, including SKILL.md. Cases are an array of `{input,contains}` where contains is a nonempty string array. The same slug creates another version. Owners, [managers within scope](identity.md#team-and-department-managers) and administrators can update.
- `GET /skills/{slug}/download` returns the current released ZIP. Clients can pass the displayed `released.id` as `?expected_release={uuid}`. If the release has changed, the server returns 409 without recording a download. Refresh the skill before retrying. `GET /skills/{slug}/manifest` returns `{slug,version,files}`, mapping relative names to SHA-256 hex digests. `GET /skills/{slug}/versions/{id}` returns the visible version with files and cases for inspection.
- `POST /skills/{slug}/versions/{id}/review` accepts `{decision:"approved"|"rejected"}` from an administrator or manager within scope. Include optional `feedback` with either decision. Each decision replaces any prior feedback. Reviewers and the owner can read feedback while the version is unreleased. After release only reviewers can read it. Release-only APIs always omit feedback. `POST /skills/{slug}/versions/{id}/retry` retries failed or unavailable checks.
- `GET /capabilities` returns booleans including `evaluation`. `POST /playground` accepts `{instruction,input}` and returns `{output}`. Playground and assistance return 502 `The answer was longer than the limit` when the model's answer is [cut off](local-model.md#request-limits). Evaluation uses the configured model only.

Both `changelog` and `feedback` accept up to 4096 characters of nonblank text or null. MCP `submit` and `review` accept the same optional fields under their existing scopes.

## Gateway administration

These routes require an administrator portal session. See [gateway setup](local-model.md) for destination and operator controls.

- `GET /gateway` returns `{enabled,managed,base_url,model,has_key}`. When `managed` is true, the operator controls the connection and changes return 409.
- `POST /gateway/test` accepts `{base_url,model,key_action,key?}`. Use `replace` with a new bearer key, `keep` for a saved key at the same base URL, or `remove` for keyless operation. A successful synthetic probe returns `{"ok":true}` without saving.
- `POST /gateway` accepts the same fields and runs a fresh probe before saving. `POST /gateway/disable` deletes the saved connection. Both return the updated settings without the key.

## Identity policy

These routes require a local administrator portal session. See [policy behavior](federation.md#policy-behavior).

- `GET /access/policy` returns the saved policy, its `revision`, the directory `groups` and `enroll`, the IDs of every OIDC-enrolled account.
- `POST /access/policy` accepts `{mode,rules,group_claim,binding_claim,create_users,allow_multiple_departments,enroll,release,confirm_admin,confirm_binding,revision}`. In a write, `enroll` lists accounts to add and `release` lists OIDC-enrolled accounts to return to local control, each up to 1000 IDs. Accounts in neither list stay enrolled while the mode remains `oidc`. Leaving an account out of `enroll` no longer releases it. Scripts that released accounts that way must list them in `release`. Leaving `oidc` mode releases all of them. An ID in both lists, or a `release` ID that is not OIDC-enrolled, returns 422.
- Without `preview`, the request returns `{preview,changes}` and saves nothing. Send the same body with that `preview` value to apply it. A stale `revision`, or a change to the previewed impact, returns 409. First sign-ins that only add accounts staying enrolled in `oidc` mode do not invalidate a preview.

## Local examples

For the example in `examples/meeting-summary/`, upload SKILL.md as the main file and enter the example cases separately. Example content uses synthetic data. A model response still has to satisfy the cases before publication.
