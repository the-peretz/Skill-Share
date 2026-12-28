# Admin Analytics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Give administrators a current view of skill adoption and pending reviews alongside time-based usage and releases.

**Architecture:** One portal-admin endpoint serves bounded PostgreSQL aggregates and zero-filled daily data. React renders the report from a keyed Resource and links into the existing catalog and queue. No external providers, migrations, or user identifiers in the response.

**Tech Stack:** FastAPI, PostgreSQL, React, TypeScript, Playwright

---

### Contract

`GET /api/access/analytics?days=30` returns the following fields. Daily includes one row per selected UTC calendar date through today in ascending order. Lists are capped at five. Counts in this example are illustrative.

```ts
type Report = {
  days: number; as_of: string;
  released_skills: number; adopted_skills: number; installs: number;
  active_users: number; releases: number; pending_reviews: number;
  top_skills: {slug: string; name: string; installs: number}[];
  pending: {slug: string; name: string; version: string; created_at: string}[];
  daily: {date: string; active_users: number; releases: number}[];
};
```

### Task 1. Aggregate and authorize

- [x] Extend `tests/distribution_smoke.py`. Check an empty deployment, unauthenticated 401, member/CLI/MCP 403, invalid days 422, and 7/30/90 day lengths. After a second release and pending submission assert one adopted skill, one personal install, two releases and one pending review. Test account deduplication and period boundaries using isolated fixture history.
- [x] Run `python3.12 -B tests/distribution_smoke.py` with a 720s timeout and cleanup grace. Expect 404 before registration.
- [x] Create `backend/analytics.py` with `router = APIRouter(prefix="/api/access")`, `@router.get("/analytics")`, and `async def analytics(days: int = 30, viewer=Depends(admin))`. Reject anything outside (7,30,90). Include the router in `backend/app.py`. Use bound parameters and a consistent UTC cutoff. Aggregate in SQL and avoid queries per skill or day.
- [x] Derive adoption with `SELECT DISTINCT ON (slug) slug,name FROM skill_versions WHERE status='released' ORDER BY slug,sequence DESC` joined to personal installs grouped by slug. Count released skills including zeros, those with installs and total installs. Rank positive counts descending then slug. For pending, select latest by sequence across all statuses before applying `status='pending' AND decision='pending'`. Count all and return the five oldest by created_at then slug.
- [x] For active users count distinct non-null user_id for setup, login, install, uninstall and skill.* actions within the range. Use `count(*) FILTER (WHERE action='skill.release')` for publications including system events. Use UTC grouping sets or equivalent to count distinct accounts independently for daily and total. Bound by UTC midnight today minus days-1 and now, filling missing days with zeros. Document definitions in `docs/analytics.md` and link from `README.md`.
- [x] Rerun the distribution journey expecting success. Commit using `git add backend/analytics.py backend/app.py tests/distribution_smoke.py docs/analytics.md README.md && git commit -m "Aggregate workspace analytics for portal administrators"`. Request spec then quality review.

### Task 2. Build the dashboard

- [x] Extend `tests/browser_smoke.py` to check the empty state, then a real installed skill with a pending update, rank and links, period switch, Refresh, pending resolution, released count and 390px layout. Verify a non-admin cannot see or open Analytics.
- [x] Run `python -B tests/browser_smoke.py` with Playwright and 720s limit. Expect missing Analytics.
- [x] In `portal/src/main.tsx` register Analytics under Manage with a chart icon, use the existing admin route gate and render `<Analytics w={w} />`. Create `portal/src/analytics.tsx` with the contract above. Use `const [days, setDays] = useState(30)` and a local refresh revision, then `<Resource key={days + ":" + revision} load={() => w.request<Report>("/access/analytics?days=" + days)}>` to avoid stale responses and preserve the period on Refresh.
- [x] Add scoped styles to `portal/src/analytics.css`. Separate current adoption percentage with numerator and denominator, personal install counts, ranked links, pending count and oldest review links from period totals for active users and releases. Render a legible, accessible activity chart with dates, units, exact daily values and equivalent text or table. Offer 7/30/90 days, UTC dates, clear empty states and concise metric definitions. Use existing colors, responsive layouts and no new dependencies.
- [x] Rerun the browser journey and check desktop/mobile screenshots. Run `cd portal && npm run lint && npm test && npm run build` in series. Expect successful journey, no overflow, passing lint, tests and build.
- [x] Run `git diff --check`. Commit via `git add portal/src tests/browser_smoke.py && git commit -m "Show adoption, activity and reviews in admin analytics"`. Request spec, code quality and final integration reviews.

## Verification

The new endpoint and navigation assertions failed on the previous implementation and passed on the dashboard branch. Disposable database checks covered access, day boundaries, distinct counts and ranking six skills with tied totals. The browser journey covered member denial, administrator usage, keyboard focus and mobile layout. An additional sample workspace preview passed at widths from 320 to 1440 pixels under the portal content security policy. The Python checks, portal tests, lint and build passed.
