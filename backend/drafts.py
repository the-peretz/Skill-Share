"""Portal-only author work. Submission always goes through marketplace.submit."""
import asyncio
from base64 import b64decode
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, StringConstraints, model_validator

from bundles import MAX_ARCHIVE, unpack
from database import engine
from identity import Input, current_user, query
from marketplace import Package, can_review, in_scope

router = APIRouter(prefix="/api")
Partial = Annotated[str, StringConstraints(max_length=4096, pattern=r"^[^\x00]*$")]


class DraftFile(Input):
    path: Partial = Field(max_length=200)
    content: str = Field(max_length=262144, pattern=r"^[^\x00]*$")


class DraftCase(Input):
    input: Partial = ""
    expected: Partial = ""


class Draft(Input):
    name: Partial = Field(default="", max_length=100)
    slug: Partial = Field(default="", max_length=64)
    version: Partial = Field(default="", max_length=29)
    description: Partial = ""
    changelog: Partial = ""
    team_id: UUID | None = None
    department_id: UUID | None = None
    source_id: UUID | None = None
    repair_of: UUID | None = None
    source: bool = False
    files: list[DraftFile] = Field(min_length=1, max_length=64)
    cases: list[DraftCase] = Field(default_factory=lambda: [DraftCase()], min_length=1, max_length=8)

    @model_validator(mode="after")
    def limits(self):
        sizes = [len(file.content.encode()) for file in self.files]
        if self.files[0].path != "SKILL.md" or max(sizes) > 262144 or sum(sizes) > 1048576:
            raise ValueError("Invalid draft package")
        return self


class Update(Draft):
    revision: int = Field(ge=1)


class Bundle(Input):
    data: str = Field(max_length=4 * ((MAX_ARCHIVE + 2) // 3))


@router.post("/bundles/preview")
async def preview(body: Bundle, user=Depends(current_user)):
    try:
        files = await asyncio.to_thread(unpack, b64decode(body.data, validate=True))
        return Package(files=files)
    except ValueError:
        raise HTTPException(422, "Invalid or unsafe skill bundle.") from None


# Source drafts inherit the access requirements of the skill they were based on.
def allowed(user, content, skill):
    team, department = content["team_id"], content["department_id"]
    return in_scope(user, team, department) and (not content["source"] or (
        skill and skill.owner_id and (skill.team_id, skill.department_id) == (team, department)
        and (skill.owner_id == user["id"] or can_review(user, skill))
    ))


async def check(conn, user, content, lock=True):
    skill = None
    if content["source"]:
        skill = (await query(conn, """
            SELECT owner_id::text, team_id::text, department_id::text FROM skills WHERE slug=:slug
        """ + (" FOR SHARE" if lock else ""), slug=content["slug"])).first()
    if not allowed(user, content, skill):
        raise HTTPException(403, "Draft scope or skill access unavailable")


@router.get("/drafts")
async def drafts(user=Depends(current_user)):
    async with engine.connect() as conn:
        rows = await query(conn, """
            SELECT d.id, d.revision, d.updated_at, d.content->>'name' AS name,
                   d.content->>'slug' AS slug, (d.content->>'source')::boolean AS source,
                   d.content->>'team_id' AS team, d.content->>'department_id' AS department,
                   s.owner_id::text, s.team_id::text, s.department_id::text
            FROM drafts d LEFT JOIN skills s ON s.slug = d.content->>'slug'
            WHERE d.owner_id=:uid ORDER BY d.updated_at DESC
        """, uid=user["id"])
        return [dict(id=row.id, revision=row.revision, updated_at=row.updated_at,
                     name=row.name, slug=row.slug, source=row.source)
                if allowed(user, dict(team_id=row.team, department_id=row.department,
                                                      source=row.source), row) else dict(id=row.id, revision=row.revision, unavailable=True)
                for row in rows]


async def owned(conn, user, draft_id, revision=None, *, deleting=False):
    row = (await query(conn, """
        SELECT id, revision, content FROM drafts WHERE id=:id AND owner_id=:uid FOR UPDATE
    """, id=draft_id, uid=user["id"])).first()
    if not row:
        raise HTTPException(404, "Draft unavailable")
    if not deleting:
        await check(conn, user, row.content, lock=False)
    if revision is not None and revision != row.revision:
        raise HTTPException(409, "This draft changed elsewhere. Resume the latest revision before saving.")
    return row


@router.get("/drafts/{draft_id}")
async def resume(draft_id: UUID, user=Depends(current_user)):
    async with engine.begin() as conn:
        row = await owned(conn, user, draft_id)
        return dict(row.content, id=row.id, revision=row.revision)


@router.post("/drafts")
async def create(body: Draft, user=Depends(current_user)):
    async with engine.begin() as conn:
        await check(conn, user, body.model_dump(mode="json"))
        await query(conn, "SELECT id FROM users WHERE id=:uid FOR UPDATE", uid=user["id"])
        if (await query(conn, "SELECT count(*) FROM drafts WHERE owner_id=:uid", uid=user["id"])).scalar() >= 50:
            raise HTTPException(409, "Discard a draft before creating another. Limit 50.")
        return (await query(conn, """
            INSERT INTO drafts(owner_id, content) VALUES (:uid, CAST(:content AS jsonb))
            RETURNING id, revision
        """, uid=user["id"], content=body.model_dump_json())).mappings().one()


@router.put("/drafts/{draft_id}")
async def save(draft_id: UUID, body: Update, user=Depends(current_user)):
    async with engine.begin() as conn:
        await check(conn, user, body.model_dump(mode="json"))
        row = await owned(conn, user, draft_id, body.revision)
        if row.content["source"] and any(
            row.content[key] != value for key, value in body.model_dump(mode="json").items()
            if key in ("slug", "source", "team_id", "department_id")
        ):
            raise HTTPException(409, "Source skill and scope are fixed")
        return (await query(conn, """
            UPDATE drafts SET revision=revision+1, updated_at=now(), content=CAST(:content AS jsonb)
            WHERE id=:id AND owner_id=:uid RETURNING id, revision
        """, id=draft_id, uid=user["id"], content=body.model_dump_json(exclude={"revision"}))).mappings().one()


@router.delete("/drafts/{draft_id}", status_code=204)
async def discard(draft_id: UUID, revision: int = Query(ge=1), user=Depends(current_user)):
    async with engine.begin() as conn:
        await owned(conn, user, draft_id, revision, deleting=True)
        await query(conn, "DELETE FROM drafts WHERE id=:id AND owner_id=:uid", id=draft_id, uid=user["id"])
