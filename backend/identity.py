"""Local identity and shared authorization dependencies."""

import asyncio
import hashlib
import secrets
from typing import Annotated, Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from database import engine

router = APIRouter(prefix="/api")
hasher = PasswordHasher(parallelism=1)
hash_slots = asyncio.Semaphore(2)
dummy_hash = hasher.hash(secrets.token_urlsafe())
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                       max_length=100, pattern=r"^[^\x00-\x1f]+$")]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True,
                                         max_length=254, pattern=r"^[^\s@\x00]+@[^\s@\x00]+$")]
Password = Annotated[str, StringConstraints(min_length=12, max_length=256)]
Secret = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Group(Input):
    name: Name


class Login(Input):
    email: Email
    password: Secret


class Setup(Login):
    name: Name
    password: Password
    token: Secret


class NewUser(Group):
    email: Email
    password: Password
    is_admin: bool = False
    active: bool = True
    department_id: UUID | None = None
    team_ids: list[UUID] = []
    managed_team_ids: list[UUID] = []
    managed_department_id: UUID | None = None
    department_ids: list[UUID] | None = None
    managed_department_ids: list[UUID] | None = None


class Changes(Input):
    email: Email | None = None
    password: Password | None = None
    name: Name | None = None
    is_admin: bool | None = None
    active: bool | None = None
    department_id: UUID | None = None
    team_ids: list[UUID] | None = None
    managed_team_ids: list[UUID] | None = None
    managed_department_id: UUID | None = None
    department_ids: list[UUID] | None = None
    managed_department_ids: list[UUID] | None = None


class Device(Input):
    audience: Literal["cli", "mcp"]


class Approval(Device):
    user_code: Secret
    scopes: set[Literal["author", "reviewer", "delete"]] = set()


class Exchange(Device):
    device_code: Secret


def digest(value):
    return hashlib.sha256(value.encode()).digest()


async def password_operation(function, *args):
    async with hash_slots:
        return await asyncio.to_thread(function, *args)


async def query(conn, statement, **params):
    return await conn.execute(text(statement), params)


async def audit(conn, user_id, action, detail, *, skill=None, version=None, client=None):
    await query(conn, """
        INSERT INTO audit_events (user_id, action, detail, skill, version, client)
        VALUES (:actor, :action, :detail, :skill, :version, :client)
    """, actor=user_id, action=action, detail=detail, skill=skill, version=version, client=client)


USER_QUERY = """
    SELECT u.id::text AS id, u.name, u.email, u.is_admin, u.active, u.managed_by, u.granted, u.suspended,
           u.department_id::text AS department_id, u.managed_department_id::text,
           ARRAY(SELECT department_id::text FROM user_departments
                 WHERE user_id = u.id ORDER BY department_id) AS department_ids,
           ARRAY(SELECT department_id::text FROM user_departments
                 WHERE user_id = u.id AND is_manager ORDER BY department_id) AS managed_department_ids,
           ARRAY(SELECT team_id::text FROM user_teams
                 WHERE user_id = u.id AND is_manager ORDER BY team_id) AS managed_team_ids,
           ARRAY(SELECT team_id::text FROM user_teams
                 WHERE user_id = u.id ORDER BY team_id) AS team_ids
    FROM users u
"""


async def user_by_id(conn, uid):
    result = await query(conn, USER_QUERY + " WHERE u.id = :uid", uid=uid)
    return dict(result.mappings().one())


async def new_session(conn, uid, audience="portal", scopes=(), deadline=None):
    token = secrets.token_urlsafe()
    await query(conn, "DELETE FROM sessions WHERE expires <= now()")
    await query(conn, """
        INSERT INTO sessions (digest, user_id, audience, expires, mcp_scopes)
        SELECT :digest, id, :audience, COALESCE(CAST(:deadline AS timestamptz),
               now() + CASE WHEN managed_by='local' THEN interval '12 hours' ELSE interval '1 hour' END),
               :scopes FROM users WHERE id=:uid AND active AND granted AND NOT suspended
    """, digest=digest(token), uid=uid, audience=audience, scopes=list(scopes), deadline=deadline)
    return {"token": token, "user": await user_by_id(conn, uid)}


async def authenticated(request: Request):
    registration = getattr(getattr(request.scope.get("app"), "state", None), "oauth_registration", None)
    headers = {}
    if registration and request.scope.get("path") == "/mcp":
        from distribution import PUBLIC_ORIGIN
        headers["WWW-Authenticate"] = f'Bearer scope="mcp", resource_metadata="{PUBLIC_ORIGIN}/.well-known/oauth-protected-resource/mcp"'
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Bearer token required", headers=headers)
    async with engine.connect() as conn:
        result = await query(conn, USER_QUERY.replace("SELECT u.id", "SELECT s.audience, s.mcp_scopes, u.id") + """
            JOIN sessions s ON s.user_id = u.id
            WHERE s.digest = :digest AND u.active AND u.granted AND NOT u.suspended AND s.expires > now()
            AND (s.oauth_registration IS NULL OR s.oauth_registration=:registration)
        """, digest=digest(token), registration=registration)
        row = result.mappings().first()
    if not row:
        raise HTTPException(401, "Session unavailable", headers=headers)
    user = dict(row)
    if user["audience"] != "mcp":
        del user["mcp_scopes"]
    return user.pop("audience"), user, digest(token)


async def current_user(request: Request, session=Depends(authenticated)):
    audience, user, _ = session
    route = request.scope["route"].path
    personal = (
        (route == "/api/installs" and request.method == "GET")
        or (route == "/api/installs/{slug}" and request.method in {"PUT", "DELETE"})
    )
    if audience == "portal" or (audience == "cli" and personal) or (
        audience == "cli" and request.method == "GET"
        and (route in ("/api/me", "/api/skills", "/api/registry")
             or route in ("/api/skills/{slug}", "/api/skills/{slug}/versions/{vid}",
                          "/api/skills/{slug}/manifest", "/api/skills/{slug}/download")
             or route.startswith("/api/registry/"))
    ):
        return user
    raise HTTPException(403, "Token scope denied")


async def mcp_user(session=Depends(authenticated)):
    audience, user, _ = session
    if audience != "mcp":
        raise HTTPException(403, "MCP token required")
    return user


async def admin(user=Depends(current_user)):
    if not user["is_admin"]:
        raise HTTPException(403, "Administrator required")
    return user


@router.get("/me")
async def me(user=Depends(current_user)):
    return user


@router.post("/logout")
async def logout(session=Depends(authenticated)):
    audience, user, token_digest = session
    async with engine.begin() as conn:
        await query(conn, "DELETE FROM sessions WHERE digest = :d", d=token_digest)
        await audit(conn, user["id"], "logout", audience)
    return {"ok": True}


async def issue_setup():
    token = secrets.token_urlsafe()
    async with engine.begin() as conn:
        result = await query(conn, """
            UPDATE installation SET setup_digest = :digest,
                setup_expires = now() + interval '10 minutes'
            WHERE NOT initialized RETURNING id
        """, digest=digest(token))
        if not result.first():
            raise SystemExit("Already initialized")
    print(token)


@router.get("/setup")
async def setup_status():
    async with engine.connect() as conn:
        return {"required": not (await query(conn, "SELECT initialized FROM installation")).scalar_one()}


@router.post("/setup")
async def setup(body: Setup):
    async with engine.begin() as conn:
        accepted = await query(conn, """
            UPDATE installation SET initialized = true, setup_digest = NULL,
                setup_expires = NULL
            WHERE NOT initialized AND setup_digest = :digest AND setup_expires > now()
            RETURNING id
        """, digest=digest(body.token))
        if not accepted.first():
            if (await query(conn, "SELECT initialized FROM installation")).scalar_one():
                raise HTTPException(409, "Already initialized")
            raise HTTPException(403, "Invalid or expired setup token")
        uid = (await query(conn, """
            INSERT INTO users (email, name, password_hash, is_admin)
            VALUES (:email, :name, :hashed, true) RETURNING id
        """, email=body.email, name=body.name,
            hashed=await password_operation(hasher.hash, body.password))).scalar_one()
        await audit(conn, uid, "setup", "First administrator")
        return await new_session(conn, uid)


async def limit(key, maximum):
    # Commit before password verification so failed requests also consume quota.
    async with engine.begin() as conn:
        await query(conn, "DELETE FROM rate_limits WHERE expires <= now()")
        count = (await query(conn, """
            INSERT INTO rate_limits VALUES (:bucket, 1, now() + interval '1 minute')
            ON CONFLICT (bucket) DO UPDATE SET attempts = rate_limits.attempts + 1
            RETURNING attempts
        """, bucket=digest(key))).scalar_one()
    if count > maximum:
        raise HTTPException(429, "Try again in one minute")


@router.post("/login")
async def login(body: Login):
    await limit("login", 60)
    await limit("login:" + body.email, 5)
    async with engine.connect() as conn:
        row = (await query(conn, "SELECT id, password_hash FROM users WHERE email = :email AND active",
                           email=body.email)).first()
    try:
        await password_operation(hasher.verify, row.password_hash if row else dummy_hash, body.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Invalid credentials") from None
    async with engine.begin() as conn:
        if not row or not (await query(conn, """
            SELECT id FROM users WHERE id = :uid AND active AND password_hash = :hashed
            AND email = :email AND granted AND NOT suspended AND managed_by IN ('local','scim') FOR UPDATE
        """, uid=row.id, hashed=row.password_hash, email=body.email)).first():
            raise HTTPException(401, "Invalid credentials")
        await audit(conn, row.id, "login", "portal")
        await query(conn, "DELETE FROM rate_limits WHERE bucket = :bucket",
                    bucket=digest("login:" + body.email))
        return await new_session(conn, row.id)


@router.get("/users")
async def users(actor=Depends(admin)):
    async with engine.connect() as conn:
        return (await query(conn, USER_QUERY + " ORDER BY u.email")).mappings().all()


@router.get("/audit")
async def events(actor=Depends(admin)):
    async with engine.connect() as conn:
        return (await query(conn, "SELECT * FROM audit_events ORDER BY id DESC LIMIT 500")).mappings().all()


@router.post("/users")
async def create_user(body: NewUser, actor=Depends(admin), session=Depends(authenticated)):
    return await save_user(actor, session[2], None, body.model_dump(exclude_unset=True))


@router.patch("/users/{uid}")
async def edit_user(uid: UUID, body: Changes, actor=Depends(admin), session=Depends(authenticated)):
    fields = body.model_dump(exclude_unset=True)
    if not fields or any(v is None and k not in ("department_id", "managed_department_id") for k, v in fields.items()):
        raise HTTPException(422, "Invalid account changes")
    if str(uid) == actor["id"] and (fields.get("active") is False or fields.get("is_admin") is False):
        raise HTTPException(409, "Cannot remove your own administrator access")
    return await save_user(actor, session[2], uid, fields)


async def lock_portal_session(conn, uid, token_digest):
    valid = await query(conn, """
        SELECT digest FROM sessions
        WHERE digest = :digest AND user_id = :uid AND audience = 'portal'
          AND expires > clock_timestamp() FOR UPDATE
    """, digest=token_digest, uid=uid)
    if not valid.first():
        raise HTTPException(401, "Session unavailable")


def department_values(fields, key):
    plural = key + "s"
    if plural in fields:
        if key in fields or fields[plural] is None:
            raise HTTPException(422, f"Supply only {plural} as a list")
        return fields.pop(plural)
    if key in fields:
        value = fields.pop(key)
        return [value] if value else []
    return None


async def save_departments(conn, uid, departments, managers):
    if departments is not None:
        await query(conn, """
            DELETE FROM user_departments WHERE user_id=:uid AND department_id <> ALL(CAST(:ids AS uuid[]))
        """, uid=uid, ids=departments)
        await query(conn, """
            INSERT INTO user_departments (user_id, department_id)
            SELECT :uid, unnest(CAST(:ids AS uuid[])) ON CONFLICT DO NOTHING
        """, uid=uid, ids=departments)
    if managers is not None:
        rows = await query(conn, """
            UPDATE user_departments SET is_manager = department_id = ANY(CAST(:ids AS uuid[]))
            WHERE user_id=:uid RETURNING department_id
        """, uid=uid, ids=managers)
        if not set(map(str, managers)).issubset(map(str, rows.scalars())):
            raise HTTPException(422, "Department managers must belong to their departments")
    # Keep the legacy columns consistent only when the membership is unambiguous.
    await query(conn, """
        UPDATE users SET (department_id, managed_department_id) = (
            SELECT department_id, CASE WHEN is_manager THEN department_id END
            FROM (SELECT *, count(*) OVER () AS total FROM user_departments WHERE user_id=:uid) d
            WHERE total=1
        ) WHERE id=:uid
    """, uid=uid)


async def save_user(actor, token_digest, uid, fields):
    if actor["managed_by"] != "local":
        raise HTTPException(403, "Only local administrators manage accounts")
    teams = fields.pop("team_ids", None)
    managed = fields.pop("managed_team_ids", None)
    if "password" in fields:
        fields["password_hash"] = await password_operation(hasher.hash, fields.pop("password"))
    try:
        async with engine.begin() as conn:
            # Serialize account administration and recheck privileges under the lock.
            await query(conn, "SELECT id FROM installation FOR UPDATE")
            if not (await query(conn, "SELECT id FROM users WHERE id = :uid AND active AND is_admin FOR UPDATE",
                                uid=actor["id"])).first():
                raise HTTPException(403, "Administrator required")
            await lock_portal_session(conn, actor["id"], token_digest)
            current = None
            if uid is not None:
                current = (await query(conn, """SELECT managed_by,
                      (SELECT directory_active FROM scim_users WHERE user_id=:uid) AS directory_active
                      FROM users WHERE id = :uid FOR UPDATE""",
                                       uid=uid)).first()
                if not current:
                    raise HTTPException(404, "Account unavailable")
                if current.managed_by != "local":
                    allowed = {"active", "password_hash"} if current.managed_by == "scim" else {"active"}
                    if teams is not None or managed is not None or fields.keys() - allowed:
                        raise HTTPException(409, "Directory-managed account. Use Identity & Access.")
                if current.directory_active is not None and fields.get("is_admin"):
                    raise HTTPException(409, "SCIM accounts cannot be administrators")
                if "active" in fields:
                    fields["suspended"] = not fields["active"]
                    fields["active"] = fields["active"] and current.directory_active is not False
            departments = department_values(fields, "department_id")
            managers = department_values(fields, "managed_department_id")
            # Column names come exclusively from the declared Pydantic fields.
            if uid is None:
                action = "user.create"
                columns = ", ".join(fields)
                values = ", ".join(f":{key}" for key in fields)
                uid = (await query(conn, f"""
                    INSERT INTO users ({columns}) VALUES ({values}) RETURNING id
                """, **fields)).scalar_one()
            else:
                action = "user.update"
                if fields:
                    assignments = ", ".join(f"{key} = :{key}" for key in fields)
                    await query(conn, f"UPDATE users SET {assignments} WHERE id = :uid", uid=uid, **fields)
                await query(conn, "DELETE FROM sessions WHERE user_id = :uid", uid=uid)
                await query(conn, "DELETE FROM devices WHERE user_id = :uid", uid=uid)
            if departments is not None or managers is not None:
                await save_departments(conn, uid, departments, managers)
            if teams is not None:
                await query(conn, """
                    DELETE FROM user_teams WHERE user_id=:uid AND team_id <> ALL(CAST(:teams AS uuid[]))
                """, uid=uid, teams=teams)
                await query(conn, """
                    INSERT INTO user_teams (user_id, team_id)
                    SELECT :uid, unnest(CAST(:teams AS uuid[])) ON CONFLICT DO NOTHING
                """, uid=uid, teams=teams)
            if managed is not None:
                rows = await query(conn, """
                    UPDATE user_teams SET is_manager = team_id = ANY(CAST(:managed AS uuid[]))
                    WHERE user_id=:uid RETURNING team_id
                """, uid=uid, managed=managed)
                if not set(managed).issubset(rows.scalars()):
                    raise HTTPException(422, "Team managers must belong to their teams")
            await audit(conn, actor["id"], action, str(uid))
            return await user_by_id(conn, uid)
    except IntegrityError:
        raise HTTPException(409, "Duplicate email or invalid membership") from None


def register_groups(table):
    @router.get(f"/{table}", name=f"list_{table}")
    async def groups(user=Depends(current_user)):
        async with engine.connect() as conn:
            return (await query(conn, f"SELECT * FROM {table} ORDER BY name")).mappings().all()

    @router.post(f"/{table}", name=f"create_{table}")
    async def create(body: Group, actor=Depends(admin)):
        try:
            async with engine.begin() as conn:
                group = (await query(conn, f"INSERT INTO {table} (name) VALUES (:name) RETURNING *",
                                     name=body.name)).mappings().one()
                await audit(conn, actor["id"], f"{table}.create", str(group["id"]))
                return group
        except IntegrityError:
            raise HTTPException(409, "Name already exists") from None


register_groups("teams")
register_groups("departments")


@router.post("/device")
async def device(body: Device):
    await limit("device", 60)
    device_code = secrets.token_urlsafe()
    user_code = secrets.token_hex(6).upper()
    async with engine.begin() as conn:
        await query(conn, "DELETE FROM devices WHERE expires <= now()")
        await query(conn, """
            INSERT INTO devices (digest, code_digest, audience, expires)
            VALUES (:digest, :code, :audience, now() + interval '5 minutes')
        """, digest=digest(device_code), code=digest(user_code), audience=body.audience)
    return {"device_code": device_code, "user_code": user_code, "expires_in": 300}


@router.post("/device/approve")
async def approve(body: Approval, session=Depends(authenticated)):
    audience, user, token_digest = session
    if audience != "portal":
        raise HTTPException(403, "Portal session required")
    if body.scopes and body.audience != "mcp":
        raise HTTPException(403, "MCP permissions require an MCP device")
    if {"reviewer","delete"} & body.scopes:
        await admin(user)
    scopes = sorted(body.scopes)
    await limit("approve:" + user["id"], 10)
    async with engine.begin() as conn:
        # Account edits lock the user before revoking sessions and devices.
        # Read the session after acquiring that lock, with a fresh snapshot.
        await query(conn, "SELECT id FROM users WHERE id = :uid FOR UPDATE", uid=user["id"])
        await lock_portal_session(conn, user["id"], token_digest)
        result = await query(conn, """
            UPDATE devices SET user_id = :uid, mcp_scopes = :scopes,
              session_deadline=(SELECT s.expires FROM sessions s JOIN users u ON s.user_id=u.id
                  WHERE s.digest=:portal AND u.managed_by <> 'local')
            WHERE code_digest = :code AND audience = :audience
                AND user_id IS NULL AND expires > now() RETURNING digest
        """, portal=token_digest, scopes=scopes, code=digest(body.user_code.upper()), audience=body.audience, uid=user["id"])
        if not result.first():
            raise HTTPException(403, "Invalid or expired device code")
        await audit(conn, user["id"], "device.approve", " ".join([body.audience, *scopes]))
    return {"ok": True}


@router.post("/device/token")
async def exchange(body: Exchange):
    async with engine.begin() as conn:
        result = await query(conn, """
            SELECT user_id, mcp_scopes, session_deadline FROM devices
            WHERE digest = :digest AND audience = :audience AND expires > now()
        """, digest=digest(body.device_code), audience=body.audience)
        device = result.first()
        if not device:
            raise HTTPException(403, "Invalid or expired device code")
        if not device.user_id:
            raise HTTPException(428, "Waiting for approval")
        active = await query(conn, "SELECT id FROM users WHERE id = :uid AND active AND granted AND NOT suspended FOR UPDATE",
                             uid=device.user_id)
        if not active.first() or not (await query(conn, """
            DELETE FROM devices WHERE digest = :digest AND expires > clock_timestamp()
                AND (session_deadline IS NULL OR session_deadline > clock_timestamp()) RETURNING user_id
        """, digest=digest(body.device_code))).first():
            raise HTTPException(403, "Device unavailable")
        await audit(conn, device.user_id, "device.exchange", body.audience)
        return await new_session(conn, device.user_id, body.audience, device.mcp_scopes, device.session_deadline)


if __name__ == "__main__":
    asyncio.run(issue_setup())


async def record_read(user, slug, action, version, client):
    async with engine.begin() as conn:
        await audit(conn, user["id"], action, slug, skill=slug, version=version, client=client)


@router.get("/groups")
async def group_directory(user=Depends(current_user)):
    result = []
    async with engine.connect() as conn:
        for kind in ("team", "department"):
            rows = await query(conn, f"""
                SELECT g.id,g.name,ARRAY(
                    SELECT u.name FROM users u JOIN user_{kind}s m ON m.user_id=u.id
                    WHERE m.{kind}_id=g.id AND m.is_manager AND u.active ORDER BY u.name
                ) AS managers FROM {kind}s g
                WHERE :admin OR g.id=ANY(CAST(:ids AS uuid[])) ORDER BY g.name
            """, admin=user["is_admin"], ids=user[kind+"_ids"])
            result.extend(dict(row, kind=kind) for row in rows.mappings())
    return result
