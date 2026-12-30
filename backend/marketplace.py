"""Shared catalog, release authorization, and portal operations."""
import asyncio
from io import BytesIO
import json
import os
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field, StringConstraints, model_validator
from sqlalchemy.exc import IntegrityError

from analyzer import non_printing
import checks
import gateway
import connectors
from database import engine, external
import identity
from identity import audit, query
import storage

router = APIRouter(prefix="/api")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096,
                                        pattern=r"^[^\x00]+$")]


class Case(identity.Input):
    input: Text
    contains: list[identity.Name] = Field(min_length=1, max_length=16)


class Package(identity.Input):
    files: dict[str, str] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_package(self):
        if not self.files.get("SKILL.md", "").strip():
            raise ValueError("Provide SKILL.md")
        total = 0
        seen = {}
        for path, content in self.files.items():
            parts = path.split("/")
            if len(path) > 200 or len(parts) > 8:
                raise ValueError("Path too long")
            for i, part in enumerate(parts, 1):
                if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,79}", part)
                        or part.endswith(".") or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", part)):
                    raise ValueError("Unsafe filename")
                prefix = "/".join(parts[:i])
                entry = (prefix, i == len(parts))
                if seen.setdefault(prefix.lower(), entry) != entry:
                    raise ValueError("Path collision")
            size = len(content.encode())
            total += size
            if "\0" in content or size > 256 * 1024 or total > 1024 * 1024:
                raise ValueError("Invalid file or package size")
        return self


class Submission(Package):
    source_id: UUID | None = None
    repair_of: UUID | None = None
    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)
    version: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){2}$")
    name: identity.Name
    description: Text
    changelog: Text | None = None
    team_id: UUID | None = None
    department_id: UUID | None = None
    cases: list[Case] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_slug(self):
        if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", self.slug):
            raise ValueError("Reserved skill slug")
        return self


def require_printable(body):
    """Metadata is not scanned with the package, so refuse hidden characters before saving it."""
    fields = [("name", body.name), ("description", body.description), ("changelog", body.changelog or "")]
    for i, case in enumerate(body.cases):
        fields.append((f"cases.{i}.input", case.input))
        fields.extend((f"cases.{i}.contains.{j}", phrase) for j, phrase in enumerate(case.contains))
    hidden = [field for field, value in fields if non_printing(value)]
    if hidden:
        raise HTTPException(422, "Remove non-printing characters from " + ", ".join(hidden) + ".")


class Review(identity.Input):
    decision: Literal["approved", "rejected"]
    feedback: Text | None = None


class Prompt(identity.Input):
    instruction: Text
    input: Text


def in_scope(user, team, department):
    return user["is_admin"] or (
        (not team or str(team) in user["team_ids"])
        and (not department or str(department) in user["department_ids"])
    )


def can_review(user, skill):
    return user["is_admin"] or (
        in_scope(user, skill.team_id, skill.department_id)
        and (str(skill.team_id) in user["managed_team_ids"]
             or str(skill.department_id) in user["managed_department_ids"])
    )


policy = os.getenv("REQUIRE_INDEPENDENT_APPROVAL", str(external)).lower()
if policy not in ("true", "false", "1", "0"):
    raise ValueError("Set REQUIRE_INDEPENDENT_APPROVAL to true or false")
independent = policy in ("true", "1")


def approval_block(row, user):
    if independent and row["status"] == "pending":
        if not row["submitted_by"]:
            return "Submit a new version because the original submitter is unknown."
        if str(row["submitted_by"]) == user["id"]:
            return "You submitted this version. Ask another eligible reviewer to approve it."
    return None


def version_info(row, user, *, show_feedback=False):
    result = {key: row[key] for key in ("version", "scan", "evaluation", "decision", "status", "reason", "case_results")}
    result.update(name=row["name"], description=row["description"], changelog=row["changelog"])
    if show_feedback and row["feedback"]:
        result["feedback"] = row["feedback"]
    if independent and row["status"] == "pending" and row["decision"] == "approved":
        if not row["submitted_by"] or not row["approved_by"] or row["submitted_by"] == row["approved_by"]:
            result["decision"] = "pending"
    return dict(result, approval_blocked=approval_block(row, user), id=str(row["id"]),
                created_at=row["created_at"].isoformat())


async def catalog(user, released_only=False, slug=None):
    """List authorized metadata, with history when selecting a single slug."""
    async with engine.connect() as conn:
        rows = await query(conn, """
            SELECT s.slug, s.owner_id::text, s.team_id::text, s.department_id::text,
                   (SELECT count(*) FROM installs i WHERE i.slug=s.slug) AS install_count,
                   v.id, v.version, v.name, v.description, v.scan, v.evaluation, v.reason, v.case_results,
                   v.decision, v.status, v.created_at, v.submitted_by, v.approved_by, v.changelog, v.feedback
            FROM skills s JOIN skill_versions v ON v.slug=s.slug
            WHERE (:admin OR (
                (s.team_id IS NULL OR EXISTS (SELECT 1 FROM user_teams t
                  WHERE t.user_id=:uid AND t.team_id=s.team_id))
                AND (s.department_id IS NULL OR EXISTS (SELECT 1 FROM user_departments d
                  WHERE d.user_id=:uid AND d.department_id=s.department_id))
            )) AND (v.status='released' OR (:drafts AND (:admin OR s.owner_id=:uid
                OR s.team_id = ANY(CAST(:managed AS uuid[]))
                OR s.department_id = ANY(CAST(:managed_departments AS uuid[])))))
        """ + (" AND s.slug=:slug" if slug is not None else "") + " ORDER BY v.sequence DESC",
                           admin=user["is_admin"], uid=user["id"],
                           managed=user["managed_team_ids"], managed_departments=user["managed_department_ids"],
                           drafts=not released_only, slug=slug)
    skills = {}
    for record in rows:
        row = record._mapping
        key = row["slug"]
        # Draft visibility already requires ownership or review authority. A
        # release can be read by anyone in scope, including device clients.
        show_feedback = not released_only and (row["status"] != "released" or can_review(user, record))
        version = version_info(row, user, show_feedback=show_feedback)
        if key not in skills:
            skills[key] = {field: row[field] for field in (
                "slug", "owner_id", "team_id", "department_id", "name", "description", "install_count")}
            skills[key].update(latest=version, released=None)
        skill = skills[key]
        if row["status"] == "released" and not skill["released"]:
            skill["released"] = version
        if slug is not None:
            skill.setdefault("versions", []).append(version)
    return list(skills.values())


async def visible_version(user, slug, version_id=None, released_only=True):
    rows = await catalog(user, released_only=released_only, slug=slug)
    if rows:
        if version_id is None:
            return rows[0]["released"]
        for item in rows[0]["versions"]:
            if item["id"] == str(version_id):
                return item
    raise HTTPException(404, "Version unavailable")


async def package(version_id):
    async with engine.connect() as conn:
        row = (await query(conn, "SELECT manifest, cases FROM skill_versions WHERE id=:id",
                           id=version_id)).one()
    try:
        files = await asyncio.to_thread(storage.verified, version_id, row.manifest)
    except Exception:
        raise HTTPException(503, "Package unavailable") from None
    return row.manifest, files, row.cases


async def read_release(user, slug, expected_release: UUID | None = None):
    version = await visible_version(user, slug)
    if expected_release is not None and str(expected_release) != version["id"]:
        raise HTTPException(409, "The release changed. Refresh the page and try again.")
    hashes, files, _ = await package(version["id"])
    return {"slug": slug, "version": version["version"], "files": hashes}, files


@router.get("/skills")
async def listing(user=Depends(identity.current_user), auth=Depends(identity.authenticated)):
    return await catalog(user, released_only=auth[0] != "portal")


@router.get("/skills/{slug}")
async def detail(slug: str, user=Depends(identity.current_user), auth=Depends(identity.authenticated)):
    rows = await catalog(user, released_only=auth[0] != "portal", slug=slug)
    if not rows:
        raise HTTPException(404, "Skill unavailable")
    await identity.record_read(user, slug, "skill.view", rows[0]["latest"]["version"], auth[0])
    return rows[0]


@router.get("/skills/{slug}/versions/{vid}")
async def inspection(slug: str, vid: UUID, user=Depends(identity.current_user),
                     auth=Depends(identity.authenticated)):
    version = await visible_version(user, slug, vid, auth[0] != "portal")
    _, files, cases = await package(vid)
    await identity.record_read(user, slug, "skill.view", version["version"], auth[0])
    async with engine.connect() as conn:
        source = (await query(conn, """SELECT repo,path,digest FROM community_sources c
            JOIN skill_versions v ON v.source_id=c.id WHERE v.id=:id""", id=vid)).mappings().first()
    return dict(version, files=files, cases=cases, **({"source":dict(source)} if source else {}))


@router.get("/skills/{slug}/manifest")
async def manifest(slug: str, user=Depends(identity.current_user)):
    return (await read_release(user, slug))[0]


@router.get("/skills/{slug}/download")
async def download(slug: str, expected_release: UUID | None = None,
                   user=Depends(identity.current_user), auth=Depends(identity.authenticated)):
    meta, files = await read_release(user, slug, expected_release)
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    await identity.record_read(user, slug, "skill.download", meta["version"], auth[0])
    filename = f"{slug}-{meta['version']}.zip"
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


async def lock_skill(conn, slug):
    return (await query(conn, "SELECT * FROM skills WHERE slug=:slug FOR UPDATE", slug=slug)).first()


async def latest(conn, slug):
    return (await query(conn, """
        SELECT * FROM skill_versions WHERE slug=:slug ORDER BY sequence DESC LIMIT 1
    """, slug=slug)).mappings().first()


@router.post("/scan")
async def preflight(body: Package, user=Depends(identity.current_user)):
    try:
        async with asyncio.timeout(30):
            findings = await checks.scan(body.files, storage.manifest(body.files))
    except Exception:
        raise HTTPException(503, "Could not verify all files. Retry the scan.") from None
    return {"checked": len(body.files), "findings": findings}


def require_failed(version, source):
    if (not version or str(version["id"]) != str(source) or version["status"] != "pending"
            or "failed" not in (version["scan"], version["evaluation"])):
        raise HTTPException(409, "Checks or version changed. Reload before repairing.")


@router.post("/skills")
async def submit(body: Submission, user=Depends(identity.current_user)):
    if not in_scope(user, body.team_id, body.department_id):
        raise HTTPException(403, "Membership required")
    require_printable(body)
    vid = uuid4()
    try:
        async with engine.begin() as conn:
            await query(conn, """
                INSERT INTO skills (slug, owner_id, team_id, department_id)
                VALUES (:slug,:owner,:team,:dept) ON CONFLICT DO NOTHING
            """, slug=body.slug, owner=user["id"], team=body.team_id, dept=body.department_id)
            skill = await lock_skill(conn, body.slug)
            if (not in_scope(user, skill.team_id, skill.department_id)
                    or not (can_review(user, skill) or str(skill.owner_id) == user["id"])):
                raise HTTPException(403, "Owner, manager or administrator required")
            if (skill.team_id, skill.department_id) != (body.team_id, body.department_id):
                raise HTTPException(409, "Scope is fixed for this skill")
            if body.source_id:
                digest = (await query(conn, """SELECT digest FROM community_sources
                    WHERE id=:id AND state='approved' FOR SHARE""", id=body.source_id)).scalar()
                if digest != storage.manifest(body.files)["SKILL.md"]:
                    raise HTTPException(409, "Reviewed source unavailable or changed")
            if body.repair_of:
                require_failed(await latest(conn, body.slug), body.repair_of)
            result = await query(conn, """
                INSERT INTO skill_versions (id, slug, version, name, description, manifest, cases, submitted_by, changelog, source_id)
                VALUES (:id, :slug, :version, :name, :description, CAST(:manifest AS jsonb),
                        CAST(:cases AS jsonb), :actor, :changelog, :source_id) RETURNING *
            """, id=vid, source_id=body.source_id, actor=user["id"], slug=body.slug, version=body.version, name=body.name,
                                 description=body.description, changelog=body.changelog,
                                 manifest=json.dumps(storage.manifest(body.files)),
                                 cases=json.dumps([case.model_dump() for case in body.cases]))
            await query(conn, "INSERT INTO skill_jobs (version_id) VALUES (:id)", id=vid)
            await audit(conn, user["id"], "skill.submit", str(vid), skill=body.slug,
                        version=body.version, client="mcp" if "mcp_scopes" in user else "portal")
            try:
                await asyncio.to_thread(storage.store.put, vid, body.files)
            except Exception:
                raise HTTPException(503, "Package storage unavailable") from None
            return version_info(result.mappings().one(), user)
    except IntegrityError:
        raise HTTPException(409, "Duplicate version or unknown scope") from None


async def activate(conn, slug, vid):
    # Callers hold the skill lock across the latest-version test and publication.
    row = (await query(conn, """
        WITH evidence AS (
            SELECT id, (coverage IS NOT DISTINCT FROM manifest AND manifest ? 'SKILL.md') AS scanned,
                   (passed>0 AND passed=jsonb_array_length(cases)
                    AND case_results=array_fill(true, ARRAY[jsonb_array_length(cases)])) AS evaluated
            FROM skill_versions WHERE slug=:slug AND id=:id AND status='pending'
              AND decision='approved' AND scan='passed' AND evaluation='passed'
              AND (NOT :independent OR submitted_by <> approved_by)
              AND sequence=(SELECT max(sequence) FROM skill_versions WHERE slug=:slug)
        )
        UPDATE skill_versions v SET
            status=CASE WHEN scanned AND evaluated THEN 'released' ELSE 'pending' END,
            scan=CASE WHEN scanned THEN 'passed' ELSE 'error' END,
            evaluation=CASE WHEN evaluated THEN 'passed' ELSE 'error' END,
            reason=CASE WHEN NOT scanned THEN 'Incomplete scan coverage'
                        WHEN NOT evaluated THEN 'Incomplete evaluation results' ELSE '' END
        FROM evidence e WHERE v.id=e.id RETURNING v.status, v.version
    """, slug=slug, id=vid, independent=independent)).first()
    if row:
        if row.status == "released":
            await connectors.enqueue(conn, vid)
        action = "skill.release" if row.status == "released" else "skill.invalid_checks"
        await audit(conn, None, action, str(vid), skill=slug, version=row.version)


async def pending(conn, slug, vid, user, *, reviewing=False):
    skill = await lock_skill(conn, slug)
    if not skill or not in_scope(user, skill.team_id, skill.department_id):
        raise HTTPException(404, "Skill unavailable")
    if not can_review(user, skill) and (reviewing or str(skill.owner_id) != user["id"]):
        raise HTTPException(403, "Insufficient skill permissions")
    row = await latest(conn, slug)
    if row["id"] != vid or row["status"] != "pending":
        raise HTTPException(409, "Version no longer current and pending")
    return row


@router.post("/skills/{slug}/versions/{vid}/review")
async def review(slug: str, vid: UUID, body: Review, user=Depends(identity.current_user)):
    async with engine.begin() as conn:
        row = await pending(conn, slug, vid, user, reviewing=True)
        if body.decision == "approved" and (reason := approval_block(row, user)):
            raise HTTPException(403, reason)
        approver = user["id"] if independent and body.decision == "approved" else None
        await query(conn, """
            UPDATE skill_versions SET decision=:decision, approved_by=:actor, status=:status,
                feedback=:feedback WHERE id=:id
        """, id=vid, actor=approver, decision=body.decision, feedback=body.feedback,
                           status="rejected" if body.decision == "rejected" else "pending")
        await audit(conn, user["id"], "skill." + body.decision, str(vid), skill=slug,
                    version=row["version"], client="mcp" if "mcp_scopes" in user else "portal")
        await activate(conn, slug, vid)
        return version_info(await latest(conn, slug), user, show_feedback=True)


@router.post("/skills/{slug}/versions/{vid}/retry")
async def retry(slug: str, vid: UUID, user=Depends(identity.current_user)):
    async with engine.begin() as conn:
        row = await pending(conn, slug, vid, user)
        if not ({row["scan"], row["evaluation"]} & {"unavailable", "error", "failed"}):
            raise HTTPException(409, "No failed checks")
        await query(conn, """
            UPDATE skill_versions SET scan='pending', coverage=NULL, evaluation='pending',
                passed=0, case_results='{}', reason='' WHERE id=:id
        """, id=vid)
        await query(conn, "INSERT INTO skill_jobs (version_id) VALUES (:id)", id=vid)
        await audit(conn, user["id"], "skill.retry", str(vid), skill=slug,
                    version=row["version"], client="mcp" if "mcp_scopes" in user else "portal")
        return version_info(await latest(conn, slug), user, show_feedback=True)


@router.get("/capabilities")
async def capabilities(user=Depends(identity.current_user)):
    return {"evaluation": bool(gateway.active), "playground": bool(gateway.active),
            "github_import": connectors.import_enabled, "deliveries": list(connectors.destinations)}


@router.post("/playground")
async def playground(body: Prompt, user=Depends(identity.current_user)):
    if not gateway.active:
        raise HTTPException(503, "Ask an administrator to configure the LLM gateway")
    try:
        return {"output": await checks.generate(body.instruction, body.input)}
    except gateway.AnswerTooLong as exc:
        raise HTTPException(502, str(exc)) from None
    except Exception:
        raise HTTPException(503, "Model unavailable") from None


class Confirmation(identity.Input):
    version_id: UUID
    confirmation: str = Field(max_length=128)


async def deletion_info(conn, slug):
    if not await lock_skill(conn, slug):
        raise HTTPException(404, "Skill unavailable")
    row = await latest(conn, slug)
    count = (await query(conn, "SELECT count(*) FROM skill_versions WHERE slug=:s", s=slug)).scalar()
    return dict(version_id=str(row["id"]), confirmation=f"DELETE {slug}@{row['version']}", versions=count)


@router.get("/skills/{slug}/deletion")
async def preview_deletion(slug: str, actor=Depends(identity.admin)):
    async with engine.begin() as conn:
        return await deletion_info(conn, slug)


@router.post("/skills/{slug}/deletion")
async def delete_skill(slug: str, body: Confirmation, actor=Depends(identity.admin)):
    async with engine.begin() as conn:
        info = await deletion_info(conn, slug)
        if str(body.version_id) != info["version_id"] or body.confirmation != info["confirmation"]:
            raise HTTPException(409, "Check the latest version and confirmation")
        versions = "SELECT id FROM skill_versions WHERE slug=:slug"
        await query(conn, "INSERT INTO package_purges(version_id) " + versions, slug=slug)
        for table in ("skill_jobs", "release_deliveries"):
            await query(conn, f"DELETE FROM {table} WHERE version_id IN ({versions})", slug=slug)
        await query(conn, """DELETE FROM drafts WHERE content->>'slug'=:slug
                             AND content->>'source'='true'""", slug=slug)
        await query(conn, "DELETE FROM skill_versions WHERE slug=:slug", slug=slug)
        await query(conn, "DELETE FROM skills WHERE slug=:slug", slug=slug)
        await audit(conn, actor["id"], "skill.delete", info["version_id"], skill=slug,
                    client="mcp" if "mcp_scopes" in actor else "portal")
        return dict(queued=info["versions"])
