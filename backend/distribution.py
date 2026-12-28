"""Release-only distribution and subscriptions for the current user."""
import asyncio
import base64
import gzip
import hashlib
from io import BytesIO
import json
import os
import re
import tarfile
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from database import engine
from identity import lock_portal_session, audit, record_read, authenticated, current_user, query
from marketplace import in_scope, catalog, package, read_release, visible_version

router = APIRouter(prefix="/api")


def public_origin(value):
    if not value:
        return ""
    try:
        url = urlsplit(value)
        loopback = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        if ((url.scheme == "https" or loopback) and url.hostname and url.port != 0
                and url.username is None and url.path in ("", "/")
                and re.fullmatch(r"[a-zA-Z0-9.\[\]:-]+", url.netloc)
                and value == url.geturl()):
            return value.rstrip("/")
    except ValueError:
        pass
    raise ValueError("Set PUBLIC_ORIGIN to a bare HTTPS origin or loopback HTTP origin")


PUBLIC_ORIGIN = public_origin(os.environ.get("PUBLIC_ORIGIN"))



@router.get("/installs")
async def installs(user=Depends(current_user)):
    async with engine.connect() as conn:
        slugs = set((await query(conn, "SELECT slug FROM installs WHERE user_id=:uid",
                                 uid=user["id"])).scalars())
        assigned = set((await query(conn, """SELECT a.slug FROM department_assignments a
            JOIN skills s ON a.slug=s.slug JOIN user_departments d ON d.department_id=s.department_id
            WHERE d.user_id=:uid AND (s.team_id IS NULL OR EXISTS (
                SELECT FROM user_teams t WHERE t.team_id=s.team_id AND t.user_id=d.user_id))""", uid=user["id"])).scalars())
    result = []
    for skill in await catalog(user, released_only=True):
        sources = [label for label, entries in (("personal", slugs), ("department", assigned))
                   if skill["slug"] in entries]
        if sources:
            result.append(dict(skill, install_sources=sources))
    if not result:
        return result

    # Choose the latest account event first so a current download clears the notice.
    async with engine.connect() as conn:
        rows = await query(conn, """
            SELECT cur.slug, prev.version
            FROM skill_versions cur
            CROSS JOIN LATERAL (
                SELECT version, created_at FROM audit_events
                WHERE skill=cur.slug AND user_id=:uid AND action IN ('install','skill.download')
                ORDER BY id DESC LIMIT 1
            ) recent
            JOIN skill_versions prev ON prev.slug=cur.slug AND prev.version=recent.version
                AND prev.status='released' AND prev.sequence<cur.sequence
                AND prev.created_at<=recent.created_at
            WHERE cur.id = ANY(CAST(:ids AS uuid[])) AND cur.status='released'
        """, uid=user["id"], ids=[skill["released"]["id"] for skill in result])
    updates = {row.slug: row.version for row in rows}
    for skill in result:
        skill["update_from"] = updates.get(skill["slug"])
    return result


@router.get("/assignments/{slug}")
@router.put("/assignments/{slug}")
@router.delete("/assignments/{slug}")
async def assignment(slug: str, request: Request, session=Depends(authenticated)):
    audience, user, proof = session
    if audience != "portal":
        raise HTTPException(403, "Portal session required")
    async with engine.begin() as conn:
        await query(conn, "SELECT id FROM users WHERE id=:uid FOR UPDATE", uid=user["id"])
        await lock_portal_session(conn, user["id"], proof)
        skill = (await query(conn, """SELECT s.team_id, s.department_id FROM skills s
            WHERE slug=:slug AND department_id IS NOT NULL AND EXISTS
              (SELECT FROM skill_versions v WHERE v.slug=s.slug AND v.status='released')
            FOR UPDATE""", slug=slug)).first()
        if not skill or not (user["is_admin"] or (
                str(skill.department_id) in user["managed_department_ids"]
                and in_scope(user, skill.team_id, skill.department_id))):
            raise HTTPException(403, "A released skill and department management rights are required")
        if request.method != "GET":
            enable = request.method == "PUT"
            statement = ("INSERT INTO department_assignments(slug,assigned_by) VALUES(:slug,:uid) "
                         "ON CONFLICT DO NOTHING" if enable else
                         "DELETE FROM department_assignments WHERE slug=:slug")
            change = await query(conn, statement, slug=slug, uid=user["id"])
            if change.rowcount:
                await audit(conn, user["id"], "distribution.enable" if enable else "distribution.disable",
                            str(skill.department_id), skill=slug, client="portal")
        return {"enabled": bool((await query(conn, "SELECT 1 FROM department_assignments WHERE slug=:slug",
                                             slug=slug)).first())}


async def subscribe(user, slug, enabled, client="mcp"):
    version = None
    if enabled:
        version = (await visible_version(user, slug))["version"]
        statement = "INSERT INTO installs VALUES (:uid,:slug) ON CONFLICT DO NOTHING"
    else:
        statement = "DELETE FROM installs WHERE user_id=:uid AND slug=:slug"
    async with engine.begin() as conn:
        change = await query(conn, statement, uid=user["id"], slug=slug)
        if change.rowcount:
            await audit(conn, user["id"], "install" if enabled else "uninstall", slug,
                        skill=slug, version=version, client=client)
    return {"ok": True}


@router.put("/installs/{slug}")
async def install(slug: str, user=Depends(current_user), auth=Depends(authenticated)):
    return await subscribe(user, slug, True, auth[0])


@router.delete("/installs/{slug}")
async def uninstall(slug: str, user=Depends(current_user), auth=Depends(authenticated)):
    return await subscribe(user, slug, False, auth[0])


@router.get("/registry")
async def registry(user=Depends(current_user)):
    return await catalog(user, released_only=True)


async def details(user, slug):
    rows = await catalog(user, released_only=True, slug=slug)
    if not rows:
        raise HTTPException(404, "Skill unavailable")
    return rows[0]


async def release(user, slug, version=None):
    if version is None:
        return await read_release(user, slug)
    for item in (await details(user, slug))["versions"]:
        if item["version"] == version:
            hashes, files, _ = await package(item["id"])
            return {"slug": slug, "version": version, "files": hashes}, files
    raise HTTPException(404, "Version unavailable")


def tarball(meta, files, scoped=False):
    # Keep all submitted files outside the npm package root, including any package.json.
    metadata = {"name": ("@skill-share/" if scoped else "") + meta["slug"], "version": meta["version"], "private": True}
    entries = {"package.json": json.dumps(metadata), "manifest.json": json.dumps(meta, sort_keys=True)}
    entries.update(("skill/" + path, files[path]) for path in sorted(files))
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, value in entries.items():
            data = value.encode()
            member = tarfile.TarInfo("package/" + name)
            member.size = len(data)
            archive.addfile(member, BytesIO(data))
    return gzip.compress(buffer.getvalue(), mtime=0)


@router.get("/registry/@skill-share/{slug}")
@router.get("/registry/{slug}")
async def packument(slug: str, request: Request, user=Depends(current_user)):
    meta, files = await read_release(user, slug)
    scoped = request.url.path.startswith("/api/registry/@skill-share/")
    blob = await asyncio.to_thread(tarball, meta, files, scoped)
    version = meta["version"]
    base = PUBLIC_ORIGIN or str(request.base_url).rstrip("/")
    name = ("@skill-share/" if scoped else "") + slug
    path = f"/api/registry/{name}/-/{slug}-{version}.tgz"
    url = base + path
    digest = base64.b64encode(hashlib.sha512(blob).digest()).decode()
    entry = {"name": name, "version": version, "dist": {"tarball": str(url), "integrity": "sha512-" + digest}}
    return {"name": name, "dist-tags": {"latest": version}, "versions": {version: entry}}


@router.get("/registry/@skill-share/{slug}/-/{filename}")
@router.get("/registry/{slug}/-/{filename}")
async def npm_download(slug: str, filename: str, request: Request, user=Depends(current_user)):
    if not filename.startswith(slug + "-") or not filename.endswith(".tgz"):
        raise HTTPException(404, "Package unavailable")
    meta, files = await release(user, slug, filename[len(slug) + 1:-4])
    scoped = request.url.path.startswith("/api/registry/@skill-share/")
    blob = await asyncio.to_thread(tarball, meta, files, scoped)
    await record_read(user, slug, "skill.download", meta["version"], "npm")
    return Response(blob, media_type="application/octet-stream")


@router.get("/registry/{slug}/manifest")
async def manifest(slug: str, user=Depends(current_user)):
    return (await read_release(user, slug))[0]
