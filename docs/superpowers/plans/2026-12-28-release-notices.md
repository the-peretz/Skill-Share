# Skill Release Notices Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Highlight newly released versions of skills in My installs.

**Architecture:** Match existing per-user audit evidence against visible released subscriptions in one batched query. React reads a nullable previous version and filters the already loaded cards. No schema change, background jobs or extra browser requests.

**Tech Stack:** FastAPI, PostgreSQL, React, Playwright

---

### Task 1. Detect new releases

- [x] Extend `tests/distribution_smoke.py` to assert `call("/api/installs", admin)[0]["update_from"] == "1.0.0"` after 1.0.1 releases with 1.0.2 pending. Expect null initially, on no history and after current download. Verify access isolation.
- [x] Run `python3.12 -B tests/distribution_smoke.py` under a 720s timeout. Expect missing field failure.
- [x] In `backend/distribution.py` add `update_from` to each GET installs row after applying existing subscription and catalog checks. For visible slugs use one SQL statement joining current release IDs to older released versions of that slug by sequence. Find the latest account event using `WHERE user_id=:uid AND action IN ('install','skill.download') ORDER BY id DESC LIMIT 1` per slug via LATERAL using audit_skill_idx. Select the latest event before comparing versions. Match version to a released row created no later than the event to exclude reused names. Only emit an older version or null. Do not expose raw audit fields.
- [x] Rerun the distribution smoke test expecting success. Document account-level semantics in `docs/clients.md`. Commit via `git add backend/distribution.py tests/distribution_smoke.py docs/clients.md && git commit -m "Detect new subscribed releases from account history"`.

### Task 2. Show updates and offer an action

- [x] Extend `tests/browser_smoke.py` after existing catalog return assertions. Confirm a pending version shows no notice. Approve 1.2.0, wait for publication, then check one notice and the version pair, toggling the filter, following a detail link, returning and resetting. Download the new ZIP and verify the notice clears on return.
- [x] Run `python -B tests/browser_smoke.py` with Playwright and a 720s limit. Expect the missing notice assertion to fail.
- [x] In `portal/src/catalog-state.tsx` add `updatesOnly: false` to defaults. In `portal/src/catalog.tsx` type the optional `update_from?: string | null`, compute count from the unfiltered installs list, and offer an accessible pressed toggle for new releases. Apply `!updatesOnly || Boolean(s.update_from)` alongside existing filters. Ensure Clear filters and the empty state handle zero matches. Add a New release badge, old and current versions and concise account-level download or sync guidance. Use existing design tokens in `portal/src/styles.css` if needed. Preserve other modes.
- [x] Run the browser journey again, then `cd portal && npm run lint && npm test && npm run build`. Expect all to pass including mobile layout. Check `git diff --check`.
- [x] Commit via `git add portal/src tests/browser_smoke.py && git commit -m "Highlight new releases in My installs"`. Request independent spec and quality reviews after each task.

## Verification

The distribution test first failed on the missing update_from field. The browser test then reproduced the missing badge and missing empty state. Both disposable journeys passed after implementation. The portal passed lint, all 12 unit tests and its production build. The Python suite passed 29 unit tests and 5 distribution checks.
