"""Workspace totals for portal administrators."""
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException

from database import engine
from identity import admin, query
import marketplace

router = APIRouter(prefix="/api/access")


@router.get("/analytics")
async def analytics(days: int = 30, viewer=Depends(admin)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Choose 7, 30 or 90 days")

    async with engine.begin() as conn:
        await query(conn, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        as_of = (await query(conn, "SELECT now()")).scalar_one().astimezone(UTC)
        start = datetime.combine(as_of.date(), datetime.min.time(), UTC) - timedelta(days=days - 1)

        adoption = (await query(conn, """
            WITH released AS (
                SELECT DISTINCT ON (slug) slug, name FROM skill_versions
                WHERE status='released' ORDER BY slug, sequence DESC
            ), counts AS (
                SELECT r.slug, r.name, count(i.slug) AS installs
                FROM released r LEFT JOIN installs i USING (slug)
                GROUP BY r.slug, r.name
            )
            SELECT count(*) AS released_skills,
                   count(*) FILTER (WHERE installs > 0) AS adopted_skills,
                   coalesce(sum(installs), 0)::bigint AS installs,
                   ARRAY(SELECT to_jsonb(top_skill) FROM (
                       SELECT * FROM counts WHERE installs > 0
                       ORDER BY installs DESC, slug LIMIT 5
                   ) top_skill) AS top_skills
            FROM counts
        """)).mappings().one()

        reviews = (await query(conn, """
            WITH latest AS (
                SELECT DISTINCT ON (slug) slug, name, version, created_at, status, decision,
                       submitted_by, approved_by
                FROM skill_versions ORDER BY slug, sequence DESC
            )
            SELECT slug, name, version, created_at, count(*) OVER () AS total
            FROM latest WHERE status='pending' AND (
                decision='pending' OR (
                    :independent AND decision='approved'
                    AND (submitted_by IS NULL OR approved_by IS NULL OR submitted_by=approved_by)
                )
            )
            ORDER BY created_at, slug LIMIT 5
        """, independent=marketplace.independent)).all()

        activity = (await query(conn, """
            SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
                   count(DISTINCT user_id) AS active_users,
                   count(*) FILTER (WHERE action='skill.release') AS releases
            FROM audit_events
            WHERE created_at >= :start AND created_at <= :as_of
              AND (action IN ('setup', 'login', 'install', 'uninstall') OR action LIKE 'skill.%')
            GROUP BY GROUPING SETS ((day), ())
        """, start=start, as_of=as_of)).all()

    by_day = {row.day: dict(active_users=row.active_users, releases=row.releases) for row in activity}
    daily = []
    for offset in range(days):
        day = start.date() + timedelta(days=offset)
        daily.append(dict(date=day, **by_day.get(day, dict(active_users=0, releases=0))))
    pending = [dict(slug=r.slug, name=r.name, version=r.version, created_at=r.created_at) for r in reviews]
    return dict(days=days, as_of=as_of, **adoption, **by_day[None], daily=daily,
                pending_reviews=reviews[0].total if reviews else 0, pending=pending)
