"""SCIM 2.0 directory and recovery administrator provisioning controls."""
import json
import os
import re
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool
from sqlalchemy.exc import IntegrityError

import access
from database import engine
from distribution import public_origin
from federation import settings
from identity import Email, Input, Name, audit, digest, hasher, password_operation, query

router = APIRouter()
CONTROL = "/api/access/scim"
BASE = "/scim/v2"
CORE = "urn:ietf:params:scim:schemas:core:2.0:"
MESSAGE = "urn:ietf:params:scim:api:messages:2.0:"
USER = CORE + "User"
GROUP = CORE + "Group"
ExternalId = Annotated[str, Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f]+$")]


def read_only():
    return "SCIM_TOKEN" in settings


async def expected_token(conn):
    if read_only():
        return settings["SCIM_TOKEN"]
    return (await query(conn, "SELECT token_digest FROM scim_status")).scalar_one()


async def enabled(conn):
    return bool(await expected_token(conn))


@router.get(CONTROL)
async def status(session=Depends(access.recovery)):
    async with engine.connect() as conn:
        row = (await query(conn, """
            SELECT last_users_get,last_group_sync,last_change,last_error,last_error_at FROM scim_status
        """)).mappings().one()
        origin = public_origin(os.getenv("PUBLIC_ORIGIN"))
        return dict(row, enabled=await enabled(conn), read_only=read_only(),
                    base_url=origin + BASE if origin.startswith("https://") else None,
                    operations=["Users", "Groups", "GET", "POST", "PUT", "PATCH", "DELETE"])


@router.post(CONTROL + "/generate")
@router.post(CONTROL + "/rotate")
@router.delete(CONTROL, status_code=204, response_class=Response)
async def change_token(request: Request, session=Depends(access.recovery)):
    action = "revoke" if request.method == "DELETE" else request.url.path.rsplit("/", 1)[1]
    async with engine.begin() as conn:
        await access.lock_admin(conn, session)
        if read_only():
            raise HTTPException(409, "SCIM is configured through the environment")
        if await enabled(conn) == (action == "generate"):
            raise HTTPException(409, "SCIM token state changed")
        token = None if action == "revoke" else secrets.token_urlsafe(48)
        await query(conn, """UPDATE scim_status SET token_digest=:value, last_users_get=NULL,
                    last_group_sync=NULL, last_error=NULL, last_error_at=NULL""",
                    value=digest(token) if token else None)
        await audit(conn, session[1]["id"], "scim." + action, "provisioning token")
    if token:
        return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})
    return Response(status_code=204)


class SCIMResponse(JSONResponse):
    media_type = "application/scim+json"


class SCIMError(Exception):
    def __init__(self, status, detail):
        self.status = status
        self.detail = detail


async def error_response(request, exc):
    if getattr(request.state, "provisioner", False):
        async with engine.begin() as conn:
            await query(conn, "UPDATE scim_status SET last_error=:error,last_error_at=clock_timestamp()",
                        error=exc.detail)
    return SCIMResponse({"schemas": [MESSAGE + "Error"], "status": str(exc.status), "detail": exc.detail},
                        status_code=exc.status,
                        headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else None)


async def provisioner(request: Request):
    writing = request.method != "GET"
    try:
        async with engine.begin() as conn:
            if writing:
                await query(conn, "SELECT id FROM installation FOR UPDATE")
            expected = await expected_token(conn)
            if not expected:
                raise SCIMError(404, "SCIM disabled")
            scheme, _, value = request.headers.get("Authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not secrets.compare_digest(digest(value), expected):
                raise SCIMError(401, "Provisioning token required")
            request.state.provisioner = True
            yield conn
            if writing:
                await query(conn, "UPDATE scim_status SET last_change=clock_timestamp()")
    except (ValueError, TypeError, KeyError, RecursionError):
        raise SCIMError(400, "Invalid SCIM request or operation") from None
    except IntegrityError:
        raise SCIMError(409, "Resource or identifier already in use") from None


Connection = Annotated[object, Depends(provisioner, scope="function")]
directory = APIRouter(prefix=BASE, default_response_class=SCIMResponse)


def collection(items, start=1, total=None):
    return {"schemas": [MESSAGE + "ListResponse"], "totalResults": len(items) if total is None else total,
            "startIndex": start, "itemsPerPage": len(items), "Resources": items}


async def listing(conn, request, statement, columns, resource):
    params = request.query_params
    start = min(2**63 - 1, max(1, int(params.get("startIndex", 1))))
    count = max(0, min(int(params.get("count", 100)), 100))
    values = {}
    if params.get("filter"):
        match = re.fullmatch(r'([a-zA-Z]+) +eq +("(?:[^"\\]|\\.)+")', params["filter"], re.I)
        if not match or match[1].lower() not in columns:
            raise SCIMError(400, "Unsupported equality filter")
        field = match[1].lower()
        value = json.loads(match[2])
        if "\x00" in value:
            raise ValueError()
        statement += " AND " + columns[field] + "=:value"
        values["value"] = value.lower() if field == "username" else value
    total = (await query(conn, "SELECT count(*) FROM (" + statement + ") AS filtered", **values)).scalar_one()
    rows = await query(conn, statement + " ORDER BY 1 LIMIT :n OFFSET :offset",
                       n=count, offset=start - 1, **values)
    return collection([resource(row) for row in rows.mappings()], start, total)


def operations(body):
    if (not isinstance(body, dict) or body.keys() - {"schemas", "Operations"}
            or body.get("schemas", [MESSAGE + "PatchOp"]) != [MESSAGE + "PatchOp"]
            or not isinstance(body.get("Operations"), list) or not body["Operations"]):
        raise ValueError()
    for op in body["Operations"]:
        if (not isinstance(op, dict) or op.keys() - {"op", "path", "value"}
                or not isinstance(op.get("path", ""), str)):
            raise ValueError()
        action = str(op["op"]).lower()
        if action not in {"add", "replace", "remove"}:
            raise ValueError()
        if "path" in op:
            fields = {op["path"]: op.get("value") if action == "remove" else op["value"]}
        else:
            fields = op["value"]
            if action == "remove" or not isinstance(fields, dict) or not fields:
                raise ValueError()
        for path, value in fields.items():
            yield action, path, value


class FullName(Input):
    formatted: Name | None = None
    givenName: Name | None = None
    middleName: Name | None = None
    familyName: Name | None = None
    honorificPrefix: Name | None = None
    honorificSuffix: Name | None = None


class Address(Input):
    value: Email
    type: Name | None = None
    primary: StrictBool | None = None
    display: Name | None = None


class User(Input):
    schemas: list[str] = [USER]
    userName: Email
    displayName: Name | None = None
    name: FullName | None = None
    emails: list[Address] | None = None
    externalId: ExternalId | None = None
    active: StrictBool = True


SELECT = """
    SELECT u.id::text AS id, u.email AS "userName", u.name AS "displayName",
           s.directory_active AS active, s.external_id AS "externalId", s.profile
    FROM users u JOIN scim_users s ON s.user_id=u.id WHERE NOT u.is_admin
"""


def resource(row):
    return {"schemas": [USER], **row["profile"],
            **{k: v for k, v in row.items() if k != "profile" and v is not None}}


async def lookup(conn, uid):
    row = (await query(conn, SELECT + " AND u.id=:uid", uid=uid)).mappings().first()
    if not row:
        raise SCIMError(404, "Unknown user")
    return resource(row)


@directory.get("/Users")
async def users(request: Request, conn: Connection):
    response = await listing(conn, request, SELECT, {"username": "u.email", "externalid": "s.external_id"}, resource)
    await query(conn, "UPDATE scim_status SET last_users_get=clock_timestamp()")
    return response


@directory.get("/Users/{uid}")
async def user(uid: str, conn: Connection):
    return await lookup(conn, UUID(uid))


def apply_patch(current, body):
    values = {k: v for k, v in current.items() if k != "id"}
    for action, path, value in operations(body):
        if action == "remove":
            raise ValueError()
        if path.startswith("name."):
            values.setdefault("name", {})[path[5:]] = value
        elif path in {"active", "displayName", "userName", "externalId", "name", "emails"}:
            values[path] = value
        else:
            raise ValueError()
    return values


@directory.delete("/Users/{uid}", status_code=204, response_class=Response)
async def delete_user(uid: str, conn: Connection):
    key = UUID(uid)
    await lookup(conn, key)
    await query(conn, """INSERT INTO retired_subjects(issuer,subject) SELECT issuer,subject FROM oidc_links
                        WHERE user_id=:uid ON CONFLICT DO NOTHING""", uid=key)
    await query(conn, """INSERT INTO retired_external_ids SELECT external_id FROM scim_users
                        WHERE user_id=:uid AND external_id IS NOT NULL""", uid=key)
    await query(conn, "UPDATE retired_subjects SET previous_user=NULL WHERE previous_user=:uid", uid=key)
    await access.sync_user(conn, key, deleted=True)
    await query(conn, "DELETE FROM scim_users WHERE user_id=:uid", uid=key)
    await query(conn, "DELETE FROM oidc_links WHERE user_id=:uid", uid=key)
    await audit(conn, None, "scim.delete", str(key))
    return Response(status_code=204)


@directory.post("/Users", status_code=201)
async def create(request: Request, response: Response, conn: Connection):
    result = await write(conn, request)
    response.headers["Location"] = BASE + "/Users/" + result["id"]
    return result


@directory.patch("/Users/{uid}")
@directory.put("/Users/{uid}")
async def update(request: Request, uid: str, conn: Connection):
    return await write(conn, request, UUID(uid))


async def write(conn, request, uid=None):
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError()
    if uid:
        current = await lookup(conn, uid)
        if request.method == "PATCH":
            body = apply_patch(current, body)
        elif body.pop("id", str(uid)) != str(uid):
            raise ValueError()
        body.setdefault("active", current["active"])
        if "externalId" in current:
            if body.setdefault("externalId", current["externalId"]) != current["externalId"]:
                raise SCIMError(409, "Directory identifier is immutable")
    user = User.model_validate(body)
    if user.schemas != [USER] or sum(bool(e.primary) for e in user.emails or []) > 1:
        raise ValueError()
    if user.externalId and (await query(conn, "SELECT 1 FROM retired_external_ids WHERE external_id=:ext",
                                         ext=user.externalId)).first():
        raise SCIMError(409, "Directory identifier is reserved")
    name = user.displayName
    if not name and user.name:
        name = user.name.formatted or " ".join(filter(None, [user.name.givenName, user.name.familyName]))
    if not name or len(name) > 100:
        raise ValueError()
    fields = dict(name=name, email=user.userName, active=user.active)
    if uid:
        await query(conn, """
            UPDATE users SET name=:name, email=:email, active=:active AND NOT suspended WHERE id=:uid
        """, uid=uid, **fields)
        await access.revoke(conn, uid)
        action = "scim.update"
    else:
        if not (await query(conn, "SELECT initialized FROM installation")).scalar_one():
            raise SCIMError(409, "Complete local setup before provisioning")
        hashed = await password_operation(hasher.hash, secrets.token_urlsafe(48))
        uid = (await query(conn, """
            INSERT INTO users (name,email,active,password_hash)
            VALUES (:name,:email,:active,:hashed) RETURNING id
        """, hashed=hashed, **fields)).scalar_one()
        action = "scim.create"
    await query(conn, """
        INSERT INTO scim_users(user_id,external_id,directory_active,profile)
        VALUES (:uid,:ext,:active,CAST(:profile AS jsonb))
        ON CONFLICT (user_id) DO UPDATE SET external_id=excluded.external_id,
            directory_active=excluded.directory_active,profile=excluded.profile
    """, uid=uid, ext=user.externalId, active=user.active,
        profile=user.model_dump_json(include={"name", "emails"}, exclude_none=True))
    await access.sync_user(conn, uid)
    await audit(conn, None, action, str(uid))
    return await lookup(conn, uid)


@directory.get("/ServiceProviderConfig")
async def capabilities(conn: Connection):
    return {"schemas": [CORE + "ServiceProviderConfig"], "patch": {"supported": True},
            "filter": {"supported": True, "maxResults": 100},
            "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
            "changePassword": {"supported": False}, "sort": {"supported": False},
            "etag": {"supported": False},
            "authenticationSchemes": [{"type": "oauthbearertoken", "name": "Bearer token",
                                       "description": "SCIM provisioning token"}]}


def attribute(name, kind="string", *, required=False, multiple=False, children=None):
    result = dict(name=name, type=kind, required=required, multiValued=multiple,
                  mutability="readWrite", returned="default", uniqueness="none")
    if children:
        result["subAttributes"] = children
    return result


SCHEMAS = [
    dict(id=USER, name="User", schemas=[CORE + "Schema"], attributes=[
        attribute("userName", required=True), attribute("displayName"), attribute("active", "boolean"),
        attribute("externalId"), attribute("name", "complex", children=[
            attribute(field) for field in FullName.model_fields]),
        attribute("emails", "complex", multiple=True, children=[
            attribute("value", required=True), attribute("type"), attribute("display"),
            attribute("primary", "boolean")])]),
    dict(id=GROUP, name="Group", schemas=[CORE + "Schema"], attributes=[
        attribute("displayName", required=True), attribute("externalId"),
        attribute("members", "complex", multiple=True, children=[
            attribute("value", required=True), attribute("type")])])
]
TYPES = [dict(id=name, name=name, schemas=[CORE + "ResourceType"], endpoint="/" + name + "s",
              schema=CORE + name) for name in ("User", "Group")]


@directory.get("/Schemas")
async def schemas(conn: Connection):
    return collection(SCHEMAS)


@directory.get("/ResourceTypes")
async def resource_types(conn: Connection):
    return collection(TYPES)


@directory.get("/Schemas/{key}")
@directory.get("/ResourceTypes/{key}")
async def definition(key: str, request: Request, conn: Connection):
    for item in SCHEMAS if "/Schemas/" in request.url.path else TYPES:
        if item["id"] == key:
            return item
    raise SCIMError(404, "Unknown definition")


def register():
    from scim_groups import router as groups
    directory.include_router(groups)
    router.include_router(directory)


register()
