"""One authority per enrolled account. Directory mutations hold the installation lock."""
from typing import Literal
from uuid import UUID
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, TypeAdapter, ValidationError

import identity as ident
from identity import Input, query, audit
from database import engine

router = APIRouter(prefix="/api/access")


async def recovery(session=Depends(ident.authenticated)):
    audience, user, _ = session
    if audience != "portal" or not user["is_admin"] or user["managed_by"] != "local":
        raise HTTPException(403, "Local administrator required")
    return session


async def lock_admin(conn, session):
    await query(conn, "SELECT id FROM installation FOR UPDATE")
    uid = session[1]["id"]
    if not (await query(conn, """SELECT id FROM users WHERE id=:uid AND active AND is_admin
                             AND managed_by='local' FOR UPDATE""", uid=uid)).first():
        raise HTTPException(403, "Local administrator required")
    await ident.lock_portal_session(conn, uid, session[2])


class Rule(Input):
    group: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f]+$")
    team: UUID | None = None
    department: UUID | None = None
    manager: bool = False
    admin: bool = False


class Policy(Input):
    mode: Literal["manual", "combined", "oidc", "scim"] = "manual"
    rules: list[Rule] = Field(default_factory=list, max_length=500)
    group_claim: str = Field(default="groups", pattern=r"^[a-zA-Z0-9_:-]+(\.[a-zA-Z0-9_:-]+)*$", max_length=128)
    binding_claim: str = Field(default="", pattern=r"^[a-zA-Z0-9_:-]*$", max_length=128)
    create_users: bool = False
    allow_multiple_departments: bool = False
    enroll: list[UUID] = Field(default_factory=list, max_length=1000)  # Accounts to add.
    release: list[UUID] = Field(default_factory=list, max_length=1000)  # Return to local control.
    confirm_admin: bool = False
    confirm_binding: bool = False


class Change(Policy):
    revision: int
    preview: str = ""


async def read(conn):
    row = (await query(conn, "SELECT access_policy, access_revision FROM installation")).one()
    return Policy.model_validate_json(row.access_policy), row.access_revision


def resolve(policy, values):
    if not isinstance(values, list) or len(values) > 2048 or not all(
            isinstance(g, str) and 0 < len(g) <= 255 and "\x00" not in g for g in values):
        return [], "Missing or invalid groups"
    groups = set(values)
    matches = [rule for rule in policy.rules if rule.group in groups]
    if not policy.allow_multiple_departments and len({r.department for r in matches if r.department}) > 1:
        return [], "Conflicting departments"
    return matches, "Matched" if matches else "No mapped group"


async def revoke(conn, uid):
    await query(conn, "DELETE FROM sessions WHERE user_id=:uid", uid=uid)
    await query(conn, "DELETE FROM devices WHERE user_id=:uid", uid=uid)


def department_grants(rules):
    return dict(department_ids=sorted({str(r.department) for r in rules if r.department}),
                managed_department_ids=sorted({str(r.department) for r in rules if r.department and r.manager}))


async def apply(conn, uid, mode, rules, *, force=False):
    user = await ident.user_by_id(conn, uid)
    teams = sorted({str(r.team) for r in rules if r.team})
    managers = sorted({str(r.team) for r in rules if r.team and r.manager})
    departments = department_grants(rules)
    admin = mode == "oidc" and any(r.admin for r in rules)
    allowed = mode == "local" or bool(rules)
    matched = sorted({r.group for r in rules})
    expected = dict(managed_by=mode, granted=allowed, team_ids=teams, managed_team_ids=managers,
                    is_admin=admin, **departments)
    changed = any(user[k] != v for k, v in expected.items())
    await query(conn, """UPDATE users SET managed_by=:mode, granted=:allowed, matched=:matched,
        synced_at=clock_timestamp(), is_admin=:admin WHERE id=:uid""", uid=uid, mode=mode,
        allowed=allowed, matched=matched, admin=admin)
    if force or changed:
        await ident.save_departments(conn, uid, departments["department_ids"], departments["managed_department_ids"])
        await query(conn, "DELETE FROM user_teams WHERE user_id=:uid", uid=uid)
        for team in teams:
            await query(conn, "INSERT INTO user_teams(user_id,team_id,is_manager) VALUES(:u,:t,:m)",
                        u=uid, t=team, m=team in managers)
        await revoke(conn, uid)
        await audit(conn, uid, "access.refresh", mode + (" allowed" if allowed else " denied"))
    return allowed


async def groups_for(conn, uid):
    return (await query(conn, "SELECT group_id::text FROM scim_members WHERE user_id=:uid", uid=uid)).scalars().all()


async def refresh(conn, ids):
    policy, _ = await read(conn)
    if policy.mode not in ("scim", "combined"):
        return
    for uid in sorted(set(ids), key=str):
        row = (await query(conn, """SELECT u.id FROM users u JOIN scim_users s ON s.user_id=u.id
            WHERE u.id=:uid AND NOT u.is_admin FOR UPDATE OF u""", uid=uid)).first()
        if row:
            rules, _ = resolve(policy, await groups_for(conn, uid))
            await apply(conn, uid, policy.mode, rules)


async def sync_user(conn, uid, deleted=False):
    if deleted:
        await apply(conn, uid, "local", [], force=True)
        await query(conn, "UPDATE users SET suspended=true, active=false,password_hash=:h WHERE id=:u", u=uid,h=ident.dummy_hash)
    else:
        await refresh(conn, [uid])


async def drop_group(conn, group_id):
    policy, _ = await read(conn)
    if policy.mode in ("combined", "scim") and any(r.group == str(group_id) for r in policy.rules):
        policy.rules = [r for r in policy.rules if r.group != str(group_id)]
        await store(conn, policy)


async def store(conn, policy):
    await query(conn, """UPDATE installation SET access_policy=:p,
        access_revision=access_revision+1""", p=policy.model_dump_json(exclude={"enroll", "release"}))


async def directory(conn):
    return (await query(conn, "SELECT id::text,display_name FROM scim_groups ORDER BY display_name,id")).mappings().all()


@router.get("/policy")
async def status(session=Depends(recovery)):
    async with engine.connect() as conn:
        p, revision = await read(conn)
        enrolled = (await query(conn, "SELECT id FROM users WHERE managed_by='oidc'")).scalars().all()
        return dict(p.model_dump(), enroll=enrolled, revision=revision, groups=await directory(conn))


async def impact(conn, p):
    if p.mode != "oidc" and (p.enroll or p.release or p.create_users or any(r.admin for r in p.rules)):
        raise HTTPException(422, "Only OIDC-only policies can create, enroll or release users or map administrators")
    if set(p.enroll) & set(p.release):
        raise HTTPException(422, "Enroll or release each account, not both")
    if p.binding_claim and (p.mode != "combined" or not p.confirm_binding or
                            p.binding_claim.lower() in {"email", "name", "preferred_username", "upn"}):
        raise HTTPException(422, "Confirm the same immutable identifier on both channels")
    if p.binding_claim and not await verified(conn, p.binding_claim):
        raise HTTPException(422, "Test sign-in with a matching SCIM externalId before enabling automatic binding")
    if p.mode == "manual" and p.rules:
        raise HTTPException(422, "Clear rules to restore manual access")
    if any(r.admin for r in p.rules) and not p.confirm_admin:
        raise HTTPException(422, "Confirm administrator mapping")
    directory_ids = {r["id"] for r in await directory(conn)}
    teams = set((await query(conn, "SELECT id FROM teams")).scalars())
    departments = set((await query(conn, "SELECT id FROM departments")).scalars())
    for r in p.rules:
        if ((p.mode in ("combined", "scim") and r.group not in directory_ids)
                or (r.team and r.team not in teams) or (r.department and r.department not in departments)
                or not (r.team or r.department or r.admin) or (r.manager and not (r.team or r.department))):
            raise HTTPException(422, "Choose a valid group and grant")
    rows = (await query(conn, """SELECT u.id,u.email,u.is_admin,u.managed_by,
        s.user_id IS NOT NULL AS provisioned,
        EXISTS(SELECT FROM oidc_links WHERE user_id=u.id) AS linked
        FROM users u LEFT JOIN scim_users s ON s.user_id=u.id ORDER BY u.id""")).all()
    result = []
    if set(p.enroll) - {row.id for row in rows}:
        raise HTTPException(422, "Unknown account")
    if set(p.release) - {row.id for row in rows if row.managed_by == "oidc"}:
        raise HTTPException(422, "Release only OIDC-enrolled accounts")
    for row in rows:
        mode = "local"
        if p.mode in ("combined", "scim") and row.provisioned:
            if row.is_admin:
                raise HTTPException(409, "Keep an independent local administrator and demote legacy SCIM administrators first")
            mode = p.mode
        if p.mode == "oidc" and row.managed_by == "oidc":
            if row.id not in p.release:
                mode = "oidc"
        elif row.id in p.enroll:
            if row.provisioned or (row.is_admin and row.managed_by == "local") or not row.linked:
                raise HTTPException(422, "Enroll only linked, non-directory, non-recovery users")
            mode = "oidc"
        if mode == row.managed_by == "local":
            continue
        rules, reason = [], "Fresh local password required" if mode == "local" else "Sign in again"
        if mode in ("scim", "combined"):
            rules, reason = resolve(p, await groups_for(conn, row.id))
        result.append(dict(id=str(row.id), email=row.email, before=row.managed_by, after=mode,
                           reason=reason, matched=sorted({r.group for r in rules}), **department_grants(rules)))
    return result


@router.post("/policy")
async def update(body: Change, session=Depends(recovery)):
    p = Policy.model_validate(body.model_dump(exclude={"revision", "preview"}))
    async with engine.begin() as conn:
        await lock_admin(conn, session)
        _, rev = await read(conn)
        if rev != body.revision:
            raise HTTPException(409, "Policy changed. Reload and preview again.")
        changes = await impact(conn, p)
        # Accounts staying enrolled only sign in again. Leave them out of the key so
        # that first sign-ins between preview and apply do not invalidate it.
        reviewed = [c for c in changes if not c["before"] == c["after"] == "oidc"]
        key = ident.digest(json.dumps([rev, p.model_dump(mode="json"), reviewed], sort_keys=True)).hex()
        if not body.preview:
            return dict(preview=key, changes=changes)
        if body.preview != key:
            raise HTTPException(409, "Directory changed. Preview again.")
        await store(conn, p)
        for change in changes:
            uid, mode = change["id"], change["after"]
            await query(conn, "SELECT id FROM users WHERE id=:u FOR UPDATE", u=uid)
            if change["before"] != mode and mode in ("scim", "local"):
                await query(conn, """WITH removed AS (
                    DELETE FROM oidc_links WHERE user_id=:uid RETURNING issuer,subject)
                    INSERT INTO retired_subjects SELECT issuer,subject,:uid FROM removed ON CONFLICT DO NOTHING""", uid=uid)
                await query(conn, "UPDATE users SET password_hash=:hash WHERE id=:uid",
                            uid=uid, hash=ident.dummy_hash)
            rules, _ = resolve(p, change["matched"])
            await apply(conn, uid, mode, rules, force=True)
        await audit(conn, session[1]["id"], "access.policy", p.mode)
        return dict(saved=True, revision=rev+1)


def claim_groups(policy, claims):
    value = claims
    for part in policy.group_claim.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    if "hasgroups" in claims or "_claim_names" in claims:
        return None
    return value


async def identify(conn, claims):
    """Caller holds the installation lock. Commit a denied result before returning 403."""
    policy, _ = await read(conn)
    issuer, subject = claims["iss"], claims["sub"]
    if (await query(conn, "SELECT 1 FROM retired_subjects WHERE issuer=:i AND subject=:s",
                    i=issuer, s=subject)).first():
        return None
    uid = (await query(conn, "SELECT user_id FROM oidc_links WHERE issuer=:i AND subject=:s",
                       i=issuer, s=subject)).scalar()
    bind = uid is None
    if bind and policy.mode == "combined" and policy.binding_claim and await verified(conn, policy.binding_claim):
        key = claims.get(policy.binding_claim)
        if isinstance(key, str) and key and "\x00" not in key and len(key) <= 255:
            uid = (await query(conn, """SELECT user_id FROM scim_users s WHERE external_id=:key
                AND NOT EXISTS (SELECT FROM oidc_links l WHERE l.user_id=s.user_id)""", key=key)).scalar()
    if bind and policy.mode == "oidc" and policy.create_users:
        rules, _ = resolve(policy, claim_groups(policy, claims))
        if not rules or claims.get("email_verified") is not True:
            return None
        try:
            email = TypeAdapter(ident.Email).validate_python(claims.get("email"))
            name = TypeAdapter(ident.Name).validate_python(claims.get("name") or email.split("@")[0])
        except ValidationError:
            return None
        uid = (await query(conn, """INSERT INTO users(name,email,password_hash,managed_by,granted)
            VALUES(:n,:e,:h,'oidc',false) ON CONFLICT DO NOTHING RETURNING id""",
            n=name, e=email, h=ident.dummy_hash)).scalar()
        if uid:
            await audit(conn, uid, "oidc.create", str(uid))
    if not uid:
        return None
    user = (await query(conn, """SELECT managed_by,active,suspended,granted FROM users
        WHERE id=:uid FOR UPDATE""", uid=uid)).one()
    if not user.active or user.suspended:
        return None
    if user.managed_by == "oidc" and policy.mode == "oidc":
        rules, _ = resolve(policy, claim_groups(policy, claims))
        if not await apply(conn, uid, "oidc", rules):
            return None
    elif user.managed_by == "combined" and policy.mode == user.managed_by:
        record = (await query(conn, """SELECT external_id FROM scim_users
            WHERE user_id=:uid AND directory_active""", uid=uid)).first()
        if not record or not user.granted:
            return None
        if policy.binding_claim and (not record.external_id or
                                     claims.get(policy.binding_claim) != record.external_id):
            await revoke(conn, uid)
            return None
    elif user.managed_by != "local" or bind:
        return None
    if bind:
        await query(conn, "INSERT INTO oidc_links VALUES(:i,:s,:uid)", i=issuer, s=subject, uid=uid)
        await audit(conn, uid, "oidc.bind", str(uid))
    return uid


async def verified(conn, claim):
    import provider
    config = await provider.current(conn)
    if not config:
        return False
    return bool((await query(conn, """SELECT 1 FROM verified_bindings WHERE issuer=:i
        AND client_id=:c AND claim=:k""", i=config.issuer,
        c=config.client_id, k=claim)).first())
