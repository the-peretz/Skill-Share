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
from identity import audit, record_read, authenticated, current_user, query
from marketplace import catalog, package, read_release, visible_version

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
    return [s for s in await catalog(user, released_only=True) if s["slug"] in slugs]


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


@router.get("/registry/{slug}/manifest")
async def manifest(slug: str, user=Depends(current_user)):
    return (await read_release(user, slug))[0]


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


def tarball(meta, files):
    # Keep all submitted files outside the npm package root, including any package.json.
    metadata = {"name": meta["slug"], "version": meta["version"], "private": True}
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


@router.get("/registry/{slug}")
async def packument(slug: str, request: Request, user=Depends(current_user)):
    meta, files = await read_release(user, slug)
    blob = await asyncio.to_thread(tarball, meta, files)
    version = meta["version"]
    base = PUBLIC_ORIGIN or str(request.base_url).rstrip("/")
    path = request.app.url_path_for("npm_download", slug=slug, filename=f"{slug}-{version}.tgz")
    url = base + path
    digest = base64.b64encode(hashlib.sha512(blob).digest()).decode()
    entry = {"name": slug, "version": version, "dist": {"tarball": str(url), "integrity": "sha512-" + digest}}
    return {"name": slug, "dist-tags": {"latest": version}, "versions": {version: entry}}


@router.get("/registry/{slug}/-/{filename}")
async def npm_download(slug: str, filename: str, user=Depends(current_user)):
    if not filename.startswith(slug + "-") or not filename.endswith(".tgz"):
        raise HTTPException(404, "Package unavailable")
    meta, files = await release(user, slug, filename[len(slug) + 1:-4])
    blob = await asyncio.to_thread(tarball, meta, files)
    await record_read(user, slug, "skill.download", meta["version"], "npm")
    return Response(blob, media_type="application/octet-stream")
