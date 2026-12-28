# QA and 0.4.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Resolve the four QA findings and verify release artifacts.

**Architecture:** Use the immutable release UUID as a download precondition, keep form state local to its input and preserve server validation. Exercise the portal with Chromium against disposable Compose services. Ship via existing tag-based workflows.

**Tech Stack:** React, TypeScript, Python, FastAPI, Playwright, GitHub Actions.

---

Use `python -B tests/browser_smoke.py` with the Playwright environment and `python3.12 -B tests/distribution_smoke.py` for integration checks. Bound each at 720 seconds with SIGTERM cleanup. Run serially. For each task confirm the failing assertion first, verify the fix, run `git diff --check`, commit scoped files and request independent spec then code review.

### Task 1. Community attribution

- [x] In `tests/browser_smoke.py` simulate an approved source and import it into Community. Verify unedited content carries its ID, edit the instructions and reproduce the stale ID on save or submit. Use fixture responses, no live GitHub requests.
- [x] In `portal/src/editor.tsx` display a clear explanation and a `type="button"` action to `setSourceId(undefined)` whenever an attribution is present, including resumed drafts and replaced packages. Keep edits and show that review applies only to unchanged instructions. Preserve server digest checks.
- [x] Verify detaching leaves edited content intact and sends no source ID on save and submission. Run the browser journey. Commit with `git commit -m "Allow authors to detach reviewed community instructions"`.

### Task 2. Download race

- [x] In `tests/distribution_smoke.py` retain the prior release ID before publishing an update. Expect HTTP 409 on the stale request, then assert `update_from == "1.0.0"`. Cover the latest ID and unqualified clients.
- [x] In `backend/marketplace.py` add an optional `expected_release: UUID | None = None` to the ZIP route and pass it to read_release. After authorized version selection check `if expected_release is not None and str(expected_release) != version["id"]` and raise 409 with refresh guidance before package reads or download audit. Avoid a second release lookup.
- [x] In `portal/src/catalog.tsx` pass `"?expected_release=" + encodeURIComponent(released.id)`. In `tests/browser_smoke.py` verify the parameter and stale feedback, then a successful download. Update `docs/http.md`. Run distribution and browser journeys. Commit with `git commit -m "Reject stale portal downloads before recording activity"`.

### Task 3. Stale output and feedback

- [x] Extend `tests/browser_smoke.py` with a simulated delayed playground response, edit after success and department switch after a simulated failure. Check removal failure after successful test. Expect obsolete messages on baseline.
- [x] In `portal/src/editor.tsx` invalidate stale output on either input changing, avoiding obsolete in-flight responses. In `portal/src/connectors.tsx` clear errors and successes on department changes and new operations using a scoped reset in `portal/src/ui.tsx` if needed. Preserve busy protection.
- [x] Rerun the browser journey. Run `cd portal && npm run lint && npm test && npm run build`. Expect no failures. Commit with `git commit -m "Keep playground and delivery feedback scoped to current inputs"`.

### Task 4. Release readiness

- [x] Verify active version references with `git grep -n 0.3.1`. Update CLI, MCP server, portal manifests, release scripts, release and PyPI workflows, README, SECURITY and docs/releasing.md. Add docs/release-0.4.0.md. Preserve historical notes.
- [x] Configure publication of only the new GitHub release wheel on PyPI via OIDC. Validate `sha256sum --check --strict` against SHA256SUMS and compare the CLI module to the tag. Preserve environment gates. Verify `actionlint`, Python tests and portal checks. Commit with `git commit -m "Prepare Skill-Share 0.4.0"`.
- [x] Run `python3.12 scripts/release.py` and `uvx twine check --strict releases/0.4.0/*.whl`. Verify source, installer and formula. Request final integration review.

### Protected publication

Follow the owner's chosen merge and release scope. Verify remote refs, CI, and any published artifact checksums, images, Homebrew and PyPI installs.


The GitHub release and PyPI workflow histories record owner approvals and publication outcomes after the release commit.
