"""A reviewed directory of public files. Never cache third-party source text."""
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from connectors import Source, preview
from database import engine
from identity import audit, current_user, query

router = APIRouter(prefix="/api/community/sources")


async def fetch(source, user):
    content = (await preview(source, user))["content"]
    return content, sha256(content.encode()).hexdigest()


@router.post("")
async def suggest(body: Source, user=Depends(current_user)):
    _, digest = await fetch(body, user)
    async with engine.begin() as conn:
        sid = (await query(conn, """
            INSERT INTO community_sources(owner_id,repo,path,digest)
            VALUES (:actor,:repo,:path,:digest) ON CONFLICT DO NOTHING RETURNING id
        """, actor=user["id"], digest=digest, **body.model_dump())).scalar()
        if sid is None:
            raise HTTPException(409, "Already submitted")
        await audit(conn, user["id"], "community.suggest", str(sid))
        return dict(id=sid)


@router.get("")
async def directory(user=Depends(current_user)):
    async with engine.connect() as conn:
        return (await query(conn, """
            SELECT id, repo, path, digest, state, owner_id=:actor AS mine
            FROM community_sources WHERE state='approved' OR
                (state='pending' AND (:admin OR owner_id=:actor))
            ORDER BY submitted_at DESC
        """, actor=user["id"], admin=user["is_admin"])).mappings().all()


async def lookup(sid, user):
    async with engine.connect() as conn:
        row = (await query(conn, """
            SELECT * FROM community_sources WHERE id=:sid AND
                (state='approved' OR (state='pending' AND (:admin OR owner_id=:actor)))
        """, sid=sid, admin=user["is_admin"], actor=user["id"])).first()
        if not row:
            raise HTTPException(404, "Source unavailable")
        return row


@router.get("/{sid}")
async def inspect(sid: UUID, user=Depends(current_user)):
    row = await lookup(sid, user)
    text, digest = await fetch(Source(repo=row.repo, path=row.path), user)
    if digest != row.digest:
        raise HTTPException(409, "Source changed. Submit it for review again.")
    await lookup(sid, user)
    return dict(content=text, digest=digest)


@router.post("/{sid}/{decision}")
async def moderate(sid: UUID, decision: Literal["approve","reject","withdraw"], user=Depends(current_user)):
    row = await lookup(sid, user)
    mine = str(row.owner_id) == user["id"]
    if decision == "withdraw":
        if not (mine or user["is_admin"]):
            raise HTTPException(403, "Owner or administrator required")
    elif mine or not user["is_admin"]:
        raise HTTPException(403, "An independent administrator must review")
    elif row.state != "pending":
        raise HTTPException(409, "Already reviewed")
    if decision == "approve":
        await inspect(sid, user)
    state = {"approve":"approved","reject":"rejected","withdraw":"withdrawn"}[decision]
    async with engine.begin() as conn:
        result = await query(conn, """
            UPDATE community_sources SET state=:state WHERE id=:sid AND state=:previous
        """, sid=sid, previous=row.state, state=state)
        if not result.rowcount:
            raise HTTPException(409, "Source changed")
        await audit(conn, user["id"], "community." + decision, str(sid))
        return dict(state=state)
