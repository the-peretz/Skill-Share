"""SCIM v2 Users subset. A provisioner can only manage its own non-admin users."""
import re
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool
from sqlalchemy.exc import IntegrityError

from database import engine
from federation import revoke, settings
from identity import Email, Input, Name, audit, digest, hasher, password_operation, query


class SCIMResponse(JSONResponse):
    media_type = "application/scim+json"


class SCIMError(Exception):
    def __init__(self, status, detail):
        self.status = status
        self.detail = detail


async def error_response(request, exc):
    return SCIMResponse({"schemas": ["urn:ietf:params:scim:api:messages:2.0:Error"],
                         "status": str(exc.status), "detail": exc.detail}, status_code=exc.status,
                        headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else None)


async def provisioner(request: Request):
    expected = settings.get("SCIM_TOKEN")
    if not expected:
        raise HTTPException(404, "SCIM disabled")
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(digest(value), expected):
        raise SCIMError(401, "Provisioning token required")


router = APIRouter(prefix="/scim/v2/Users", dependencies=[Depends(provisioner)],
                   default_response_class=SCIMResponse)
USER = "urn:ietf:params:scim:schemas:core:2.0:User"
SELECT = """
    SELECT u.id::text AS id, u.email AS "userName", u.name AS "displayName",
           u.active, s.external_id AS "externalId"
    FROM users u JOIN scim_users s ON s.user_id=u.id WHERE NOT u.is_admin
"""


class User(Input):
    schemas: list[str] = [USER]
    userName: Email
    displayName: Name
    externalId: str | None = Field(default=None, min_length=1, max_length=255, pattern=r"^[^\x00]+$")
    active: StrictBool = True


def resource(row):
    return {"schemas": [USER], **{k: v for k, v in row.items() if v is not None}}


async def lookup(conn, uid, lock=False):
    row = (await query(conn, SELECT + " AND u.id=:uid" + (" FOR UPDATE" if lock else ""),
                       uid=uid)).mappings().first()
    if not row:
        raise SCIMError(404, "Unknown user")
    return resource(row)


@router.get("")
async def users(filter: str = "", startIndex: int = 1, count: int = 100):
    condition = ""
    params = {}
    if filter:
        match = re.fullmatch(r'(userName|externalId) +eq +"([^"\x00]+)"', filter, re.I)
        if not match:
            raise SCIMError(400, "Use userName or externalId equality")
        if match[1].lower() == "username":
            condition = " AND u.email=:value"
            params["value"] = match[2].lower()
        else:
            condition = " AND s.external_id=:value"
            params["value"] = match[2]
    startIndex = min(2**63 - 1, max(1, startIndex))
    async with engine.connect() as conn:
        total = (await query(conn, "SELECT count(*) FROM (" + SELECT + condition + ") AS filtered",
                             **params)).scalar_one()
        rows = (await query(conn, SELECT + condition + " ORDER BY u.id LIMIT :n OFFSET :offset",
                            n=max(0, min(count, 100)), offset=startIndex - 1, **params)).mappings().all()
    return {"schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
            "totalResults": total, "startIndex": startIndex, "itemsPerPage": len(rows),
            "Resources": [resource(row) for row in rows]}


@router.get("/{uid}")
async def user(uid: UUID):
    async with engine.connect() as conn:
        return await lookup(conn, uid)


def apply_patch(current, body):
    values = {k: v for k, v in current.items() if k != "id"}
    if not isinstance(body, dict) or not isinstance(body.get("Operations"), list) or not body["Operations"]:
        raise ValueError()
    for op in body["Operations"]:
        if not isinstance(op, dict) or str(op.get("op")).lower() not in {"add", "replace"}:
            raise ValueError()
        if "path" in op:
            fields = {op["path"]: op["value"]}
        else:
            fields = op["value"]
        if not isinstance(fields, dict) or not fields or fields.keys() - {"active", "displayName", "userName", "externalId"}:
            raise ValueError()
        values.update(fields)
    return values


@router.post("", status_code=201)
async def create(request: Request, response: Response):
    result = await write(request)
    response.headers["Location"] = "/scim/v2/Users/" + result["id"]
    return result


@router.patch("/{uid}")
@router.put("/{uid}")
@router.delete("/{uid}", status_code=204, response_class=Response)
async def update(request: Request, uid: UUID):
    return await write(request, uid)


async def write(request, uid=None):
    try:
        body = await request.json() if request.method != "DELETE" else None
        async with engine.begin() as conn:
            if uid:
                current = await lookup(conn, uid, lock=True)
                if request.method == "DELETE":
                    await query(conn, "UPDATE users SET active=false WHERE id=:uid", uid=uid)
                    await query(conn, "DELETE FROM scim_users WHERE user_id=:uid", uid=uid)
                    await query(conn, "DELETE FROM oidc_links WHERE user_id=:uid", uid=uid)
                    await revoke(conn, uid)
                    await audit(conn, None, "scim.delete", str(uid))
                    return Response(status_code=204)
                if request.method == "PATCH":
                    body = apply_patch(current, body)
                elif isinstance(body, dict) and body.pop("id", str(uid)) != str(uid):
                    raise ValueError()
            user = User.model_validate(body)
            if user.schemas != [USER]:
                raise ValueError()
            fields = dict(name=user.displayName, email=user.userName, active=user.active)
            if uid:
                await query(conn, """
                    UPDATE users SET name=:name, email=:email, active=:active WHERE id=:uid
                """, uid=uid, **fields)
                await query(conn, "UPDATE scim_users SET external_id=:ext WHERE user_id=:uid",
                            uid=uid, ext=user.externalId)
                await revoke(conn, uid)
                action = "scim.update"
            else:
                if not (await query(conn, "SELECT initialized FROM installation")).scalar_one():
                    raise SCIMError(409, "Complete local setup before provisioning")
                hashed = await password_operation(hasher.hash, secrets.token_urlsafe(48))
                uid = (await query(conn, """
                    INSERT INTO users (name,email,active,password_hash)
                    VALUES (:name,:email,:active,:hashed) RETURNING id
                """, hashed=hashed, **fields)).scalar_one()
                await query(conn, "INSERT INTO scim_users VALUES (:uid,:ext)", uid=uid, ext=user.externalId)
                action = "scim.create"
            await audit(conn, None, action, str(uid))
            return await lookup(conn, uid)
    except (ValueError, TypeError, KeyError):
        raise SCIMError(400, "Invalid SCIM user or operation") from None
    except IntegrityError:
        raise SCIMError(409, "Email or external ID already in use") from None
