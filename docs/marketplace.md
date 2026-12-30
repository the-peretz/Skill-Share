# Marketplace operations

Start Compose and complete [local setup](identity.md). Submit the example in
[the API guide](http.md). Use the contents of SKILL.md as the main file and
the array from cases.json as the cases. Each new version gets a fresh review.
An administrator or [manager within scope](identity.md#team-and-department-managers) can approve before or after checks run. Rejection is final for
that version. A newer submission supersedes pending versions, including approved
ones whose checks are in flight. Recency follows submission order. The last
release stays available while another submission is under review.

## Review and restore a version

Use **Version history** to inspect a version and read its changelog. Choose
**Compare with** to see how the selected version differs from another visible
version. Expand a change to read both sides. The comparison includes package
files, the name, description and evaluation cases.

Reviewers can include feedback when approving or rejecting the latest pending
version. The owner can read it until release, including on rejected versions.
Only reviewers retain access after release. Keep sensitive details out of the
changelog, which everyone with access to that version can read.

Owners, administrators and in-scope managers can select an earlier version
and choose **Restore as new version**. The editor starts with that version's
name, description, files and cases. Check the contents, enter an unused version
number and submit. The current release stays available until the new submission
passes checks and receives approval. Use **New version** to start from the
latest submission. When that submission failed its checks, the new one is
recorded as its repair and requires the failed version to still be the latest.
Choose **Detach from failed version** to submit an ordinary new version
instead, for example after a retry passed or someone else submitted.

## Independent approval

Production Compose enables `REQUIRE_INDEPENDENT_APPROVAL=true`. Every version
records who submitted it, which may differ from the skill owner. An eligible
reviewer with a different account must approve it in the portal or via MCP.
This applies to administrators too. Submitters with review permissions can
still reject their own version. Use distinct accounts for each person.

The local Compose stack defaults to `false` for single-person onboarding.
Set the flag to `true` and recreate the API to exercise the production policy.
Stop writers before changing policy or upgrading. Under this policy, pending
versions approved before migration 0010 or while the flag was off require
fresh approval. Migration 0010 recovers the submitter from a unique submission
audit event. If that record is missing or ambiguous, submit a new version.
Existing releases stay available.

## Model configuration

Administrators can [configure a gateway](local-model.md) in **Manage → LLM gateway**. Leave it disabled for local review without evaluation. Existing operator settings take precedence.

Evaluation sends the full SKILL.md as a system message and one case input
per chat completion. Playground sends the instruction and input. Consider
provider data retention and costs before enabling either. The server sends
no supporting files or expected answers separately. It requests temperature
zero and up to 512 tokens within 30 seconds. See [request limits](local-model.md#request-limits)
for models that refuse those settings. Every case needs a nonempty, completed answer
containing every expected substring, with case preserved. The version's
`case_results` array records a boolean for each completed case in input
order. Interrupted attempts may report fewer results. Model replies are
not stored. A mismatch between stored evidence and passing statuses at
release time records a retryable error. Match checks can miss incorrect
answers. Review the test cases and the package manually.

## Package checks and storage

Use 1–64 UTF-8 text files, up to 256 KiB each and 1 MiB total. Use short
ASCII path components with letters, digits, hyphens, underscores or internal
dots. A nonempty SKILL.md is required. Provide 1–8 cases, each with a
nonblank input and 1–16 nonblank expectations. Administrators and in-scope
owners and managers can retry failed or unavailable checks on the latest
pending version. Both checks run again. A successful retry can release an
already approved version immediately.

A `.skill` or ZIP import holds SKILL.md at the top of the archive, or everything
inside one folder that directly holds it, as skill packagers and folder
compression produce. The preview removes that folder from the paths. Folder
names follow the path rules above. The `__MACOSX` folder and `.DS_Store` files
that macOS adds are left out. They still count toward the path, size and
512-entry checks, though not toward the 64 files.

### Scan before submitting

On a POSIX system with Python 3.11 or newer, run the following from a trusted
Skill-Share checkout. Supply a stable, local folder or exported repository tree.

```sh
python3 -I /trusted/path/backend/analyzer.py /path/to/skill-folder
```

The command runs offline, includes hidden entries (even `.git`), and requires
no SKILL.md. It reports the file count and per-file rule codes in JSON. Exit
0 means no findings, 1 means blocked, and 2 means incomplete. The same file
count and byte limits apply. The traversal allows at most 512 entries, eight
path components and 200 characters per relative path. Links, special files,
unreadable entries, NUL bytes, invalid UTF-8 and exceeded limits stop the scan.

In **Submit skill**, optionally choose **Replace package from a folder**.
Review every listed file before selecting **Scan package**. Browsers can
omit entries. Use the offline command for full folder coverage. The signed-in
portal sends the current package to `POST /api/scan` as `{"files": {...}}`.
The server checks the package on its private scanner network without saving a
version or contacting a model. The result contains `checked` and a `findings`
map. Editing the package clears the preview. Submission always runs fresh
checks and still needs approval.

The scanner hashes every file and checks for private keys, credential
patterns, download pipelines, dynamic code, instruction overrides, non-printing
characters and the antivirus test string. Non-printing characters include ASCII
and C1 controls, text direction marks, zero width characters, invisible
Mongolian, Khmer, shorthand and musical controls, Unicode tag and supplementary
variation selector characters, a byte order mark after the start of a file, a
variation selector directly after an ASCII letter, a Mongolian variation selector
anywhere but directly after a Mongolian letter, and runs of joiners,
variation selectors, soft hyphens or blank fillers. Single joiners, soft hyphens
and variation selectors, as used in emoji and in scripts such as Persian and
Devanagari, are otherwise accepted, as are the England, Scotland and Wales
flags. The same rule applies to the name, description, changelog and evaluation
cases: submission returns 422 and names the fields to correct. Existing versions
stay readable. The portal marks hidden characters with their code points.

The credential check reads text, so it cannot tell every value from a
reference. A call, an index, `process.env.NAME` or `import.meta.env.NAME` after
a name such as `password` is not reported. It is reported when a literal is
supplied with it as a fallback, a lookup default, a branch of a conditional or
the input of a common conversion such as `str` or `Buffer.from`. Other bare
values, including attribute reads such as `settings.api_key`, are reported. A
literal passed to any other function may be missed.

A method named `eval` or `exec` is generally not reported, so regular expression
and model methods pass. It is reported on global objects such as `window`,
`globalThis`, `self`, `parent` and `builtins`, and on `opener`, `Kernel`,
`binding`, `Process`, `syscall` and `unix`. A call on one of these objects under
another name, or through a script engine's own `eval` method, may be missed.
Any `exec(` call is reported in a file that mentions `child_process`, `shelljs`
or `getRuntime(`.
Python files also undergo
syntax tree inspection for process launches and dynamic calls, including
simple import aliases. A `python-unverified` result means the parser failed
or hit complexity limits (including 65,536 characters or 12,000 lexical
matches). Simplify the file and check its syntax. Review flagged files in
the version details, rotate exposed credentials and submit corrected content
as a new version. Results include paths and rule codes, never matched lines.

Static checks can miss secrets or unsafe instructions and can flag legitimate
content. Inspect every file before approval and use least privilege when
running skills. Neither scanner nor evaluator executes the package. The
worker rejects malformed responses, incomplete coverage and digest mismatches.

Upgrading does not rescan versions that were already checked, including released
ones. Checks still queued at the time of the upgrade use the new rules. To apply
current rules to a checked version, submit its contents as a new version. Retry
is only offered for the latest pending version after a failed or unavailable
check, so it cannot recheck a version that passed or was released. A retry runs
the current rules.

The API runs one database-backed worker per process. Jobs use a five-minute
lease with a unique claim ID and up to three automatic attempts on transient
errors. Interrupted work resumes when its lease expires. Each evaluation
attempt may bill again. Check version reason and administrator audit history
for failures.

Back up the packages volume and PostgreSQL together with writes stopped.
The API creates each package once under its version UUID. A failed transaction
after a write may leave an unreferenced file. Downloads verify all contents
against the database manifest. Missing or changed files return HTTP 503.
Restore affected files from a trusted backup.

## Client integration

Use `await marketplace.catalog(user, released_only=True)` for release
metadata and `await marketplace.read_release(user, slug)` for a tuple of
manifest and verified text files. Both accept the user dictionary from the
appropriate identity dependency. Portal owners, managers and administrators have a
separate draft view. Team and department restrictions both apply when set.
Administrators have organization-wide access. Scope stays fixed across
versions.

Run `python3 -B tests/marketplace_smoke.py` to exercise the API with a
disposable database, scanner, volume and test-only model protocol fixture.
The fixture tests request and response handling. Assess actual model quality
separately against your own cases.
