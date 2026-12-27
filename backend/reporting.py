"""Administrator-only effective access and skill activity."""
from datetime import datetime
from uuid import UUID
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query

from database import engine
import provider
from identity import USER_QUERY, admin, query
from marketplace import in_scope, can_review, approval_block

router = APIRouter(prefix="/api/access")
PAGE = 40


@router.get("/activity")
async def activity(actor: UUID | None = None, skill: str = "", action: str = "",
                   since: datetime | None = None, until: datetime | None = None,
                   before: int | None = Query(default=None, gt=0, le=2**63-1), viewer=Depends(admin)):
    predicates = []
    params = {}
    for field, value, op in (("user_id", actor, "="), ("skill", skill, "="), ("action", action, "="),
                             ("created_at", since, ">="), ("created_at", until, "<"), ("id", before, "<")):
        if value is None or value == "":
            continue
        if isinstance(value, datetime) and value.tzinfo is None:
            raise HTTPException(422, "Include a time zone")
        key = "p" + str(len(params))
        predicates.append(f"e.{field} {op} :{key}")
        params[key] = value
    async with engine.connect() as conn:
        rows = (await query(conn, """SELECT e.*,u.email FROM audit_events e
            LEFT JOIN users u ON u.id=e.user_id WHERE """ + (" AND ".join(predicates) or "true")
            + " ORDER BY e.id DESC LIMIT 41", **params)).mappings().all()
    return dict(items=rows[:PAGE], next=rows[PAGE-1]["id"] if len(rows)>PAGE else None)


@router.get("/report")
async def report(user: UUID | None = None, skill: str = "", offset: int = Query(0, ge=0, le=10000000),
                 viewer=Depends(admin)):
    if not user and not skill:
        raise HTTPException(422, "Choose a user or skill")
    async with engine.connect() as conn:
        config = await provider.current(conn)
        rows = (await query(conn, """
            WITH people AS (""" + USER_QUERY + """)
            SELECT p.*,s.slug,s.owner_id::text,s.team_id::text AS team,s.department_id::text AS dept,
                t.name AS team_name,d.name AS dept_name,v.status,v.submitted_by,v.decision,
                u.synced_at,u.matched,
                EXISTS(SELECT FROM oidc_links l WHERE l.user_id=u.id AND l.issuer=:issuer) AS linked,
                (SELECT max(expires) FROM sessions WHERE user_id=u.id AND expires>now()) AS expires,
                EXISTS(SELECT FROM installs WHERE user_id=u.id AND slug=s.slug) AS installed,
                EXISTS(SELECT FROM skill_versions WHERE slug=s.slug AND status='released') AS released
            FROM people p JOIN users u ON p.id=u.id::text CROSS JOIN skills s
            LEFT JOIN teams t ON s.team_id=t.id LEFT JOIN departments d ON s.department_id=d.id
            JOIN LATERAL (SELECT * FROM skill_versions WHERE slug=s.slug ORDER BY sequence DESC LIMIT 1) v ON true
            WHERE (CAST(:uid AS uuid) IS NULL OR u.id=:uid) AND (:slug='' OR s.slug=:slug)
            ORDER BY p.email,s.slug LIMIT 41 OFFSET :offset
        """, uid=user, slug=skill, offset=offset, issuer=config.issuer if config else None)).mappings().all()
        groups = dict((await query(conn, "SELECT id::text,display_name FROM scim_groups")).all())
    items = []
    for r in rows[:PAGE]:
        enabled = r["active"] and r["granted"] and not r["suspended"]
        requires_login = r["managed_by"] in ("oidc", "combined") and not r["linked"]
        stale = r["managed_by"] == "oidc" and not r["expires"]
        enabled = enabled and not requires_login and not stale
        eligible = enabled and in_scope(r, r["team"], r["dept"])
        owner = r["id"] == r["owner_id"]
        scoped = SimpleNamespace(team_id=r["team"], department_id=r["dept"])
        reviewer = bool(enabled and can_review(r, scoped))
        reasons = []
        if requires_login:
            reasons.append("No active provider link. Sign-in or linking required")
        elif stale:
            reasons.append("Fresh group claims required at sign-in")
        elif not enabled:
            reasons.append("Suspended, inactive or missing an allowed mapping")
        elif r["is_admin"]:
            reasons.append("Administrator")
        elif not r["team"] and not r["dept"]:
            reasons.append("Global skill")
        else:
            for name, match in [(r["team_name"], r["team"] in r["team_ids"]),
                                (r["dept_name"], r["dept"] in r["department_ids"])]:
                if name:
                    reasons.append(("Member of " if match else "Missing membership in ") + name)
        if not r["released"]:
            reasons.append("No release yet")
        if owner:
            reasons.append("Owner")
        if reviewer:
            reasons.append("Reviewer")
        block = approval_block(r, r) if reviewer else None
        if block:
            reasons.append("Independent approval required")
        items.append(dict(user=r["id"], email=r["email"], skill=r["slug"], source=r["managed_by"],
            groups=r["matched"] if r["managed_by"] == "oidc" else [groups.get(k,k) for k in r["matched"]], reasons=reasons,
            synced_at=r["synced_at"], expires=r["expires"], installed=r["installed"],
            release=bool(eligible and r["released"]), drafts=bool(eligible and (owner or reviewer)),
            reviewer=reviewer, approve=bool(reviewer and r["status"] == "pending"
                                            and not block)))
    return dict(items=items, next=offset+PAGE if len(rows)>PAGE else None)
