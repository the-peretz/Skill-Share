# Catalog Return Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Preserve a user's place when opening skills from each catalog.

**Architecture:** A signed-in React provider wraps the revision-keyed Resource and owns three independent in-memory views. The hash carries only an optional fixed origin after the slug. The API remains the source of authorized results.

**Tech Stack:** React, TypeScript, Playwright, Docker Compose

---

### Task 1. Restore list controls and return navigation

- [x] In `tests/browser_smoke.py` after the pending 1.2.0 assertion, exercise Discover, My installs and Review queue. Select a matching query, team and status where available and sort by name. Open a card, check the back link destination and label, click it, then assert `page.get_by_label("Search skills").input_value() == "meeting"`. Check isolation, browser Back, Refresh, reset and logout. Use the existing meeting-summary fixture.
- [x] Run `python3 -B tests/browser_smoke.py` with a 720s limit and a 110s cleanup grace. Expect a return destination or restored value assertion failure on baseline.
- [x] Create `portal/src/catalog-state.tsx` with `type Mode = "discover" | "installs" | "review"` and defaults `{query:"", team:"", status:"", sort:"recent"}`. Use a provider with state indexed by mode and a hook to patch or reset a single view. Wrap the authenticated Resource in `portal/src/main.tsx` so revision changes retain controls and session loss unmounts them.
- [x] In `portal/src/catalog.tsx`, replace Listing's local controls with that hook, keep pending forced for review and handle stale team or popular choices. Offer one Clear filters button for any non-default control. Link cards via `"#skill/" + s.slug + (mode === "discover" ? "" : "/" + mode)`. Pass a validated origin from SkillPage to Details. Only accept installs or authorized review, otherwise use Discover. Preserve edit version IDs and existing role checks.
- [x] Rerun the browser journey expecting Portal journey passed. Run `cd portal && npm run lint && npm test && npm run build` serially expecting zero failures. Check `git diff --check`.
- [x] Commit with `git add portal/src/catalog-state.tsx portal/src/catalog.tsx portal/src/main.tsx tests/browser_smoke.py && git commit -m "Keep catalog filters and return to the originating list"`. Request spec and code reviews.

## Verification

The original browser journey with the added regression assertions failed on the lost Discover query. The same journey passed with the implementation. The portal passed lint, type checks, all 12 unit tests and its production build. The browser test uses the Playwright environment described in [verification](../../verification.md).
