# Marketplace operations

Start Compose and complete [local setup](identity.md). Submit the example in
[the API guide](http.md). Use the contents of SKILL.md as the main file and
the array from cases.json as the cases. Each new version gets a fresh review.
An administrator or [manager within scope](identity.md#team-and-department-managers) can approve before or after checks run. Rejection is final for
that version. A newer submission supersedes pending versions, including approved
ones whose checks are in flight. Recency follows submission order. The last
release stays available while another submission is under review.

## Model configuration

Leave MODEL_BASE_URL, MODEL_NAME and MODEL_API_KEY empty for local review
without a model. Evaluation will show unavailable. To enable it, set the
first two in the Compose environment and recreate the API with
`docker compose up -d api`. For example, use
`MODEL_BASE_URL=http://model:8080/v1` for an OpenAI-compatible service
named model on the default Compose network. Use its served model identifier
as MODEL_NAME. Supply MODEL_API_KEY only when needed. Use HTTPS for remote
services. The API sends a bearer key if configured. Never include credentials
in the URL.

Evaluation sends the full SKILL.md as a system message and one case input
per chat completion. Playground sends the instruction and input. Consider
provider data retention and costs before enabling either. The server sends
no supporting files or expected answers separately. It requests temperature
zero and up to 512 tokens. Every case needs a nonempty, completed answer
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

The scanner runs on a private Compose network. It hashes each text file and
looks for private key headers, shell download pipelines, eval or exec calls,
a prompt override phrase, selected control characters and the antivirus
test string. These are limited pattern checks with false positives and false
negatives. They cannot establish that code is safe, find all secrets, or
detect obfuscated instructions. Inspect every file before approval and use
least privilege when running skills. Neither scanner nor evaluator executes
the package. The worker rejects incomplete coverage and digest mismatches.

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
