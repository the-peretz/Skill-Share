# Workspace analytics

Open **Manage → Analytics** as a portal administrator. Select an activity period to change the chart and its totals. Expand **Daily values** for exact numbers. The catalog snapshot and review queue always show current data. Select **Refresh** to fetch the latest report without changing the period.

![Analytics dashboard with sample data showing adoption, personal installs, daily activity, top skills and pending reviews](images/analytics.png)

Portal administrators can request `GET /api/access/analytics?days=30`. Members and device tokens (CLI or MCP) cannot read the report. The response contains workspace aggregates and skill metadata. It includes no user identifiers and adds no tracking.

## Current catalog and review queue

These values reflect a single database snapshot regardless of the selected period.

- **Released skills** counts each slug with a released version once. Its most recent release supplies the name, even if a newer version awaits review.
- **Adopted skills** counts released slugs with at least one saved personal subscription. **Installs** counts all such subscriptions, including those saved for inactive accounts. Department assignments alone do not count. These numbers cannot establish whether a skill is present on a device or has been used.
- **Top skills** lists up to five released skills with personal subscriptions, ordered by install count descending and then slug ascending.
- **Pending reviews** counts skills whose newest submission is still pending and needs review. When independent approval is required, an earlier approval also needs review if the submitter or approver is unknown or both are the same person. A valid approval waiting for checks stays out of the queue. The queue shows up to five oldest submissions first, breaking ties by slug.

## Activity over time

Choose 7, 30 (default) or 90 UTC calendar days. Other values return HTTP 422. The window starts at midnight on the first day and includes today through the response timestamp `as_of`. The daily series runs from oldest to newest, including zeroes for days without events.

**Active users** counts distinct accounts with a recorded `setup`, `login`, `install`, `uninstall` or `skill.*` audit event. An account active on several days counts once for the period and once on each of those days. Events without a user do not contribute. This measure misses passive browsing and offline use.

**Releases** counts all `skill.release` audit events, including automated releases and multiple versions of a skill. Both activity measures depend on retained audit history.
