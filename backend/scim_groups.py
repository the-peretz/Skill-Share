"""Direct user memberships. All writes run inside the SCIM request transaction."""
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import Field, TypeAdapter

import access
from identity import Input, Name, audit, query
from scim import BASE, Connection, ExternalId, GROUP, SCIMError, SCIMResponse, listing, operations

router = APIRouter(prefix="/Groups", default_response_class=SCIMResponse)
SELECT = """
    SELECT g.id::text AS id, g.display_name AS "displayName", g.external_id AS "externalId",
           ARRAY(SELECT m.user_id FROM scim_members m WHERE m.group_id=g.id ORDER BY m.user_id) AS members
    FROM scim_groups g WHERE true
"""


class Member(Input):
    value: UUID
    type: Literal["User"] = "User"
    display: Name | None = None
    ref: str | None = Field(default=None, alias="$ref")


class Group(Input):
    schemas: list[str] = [GROUP]
    displayName: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f]+$")
    externalId: ExternalId | None = None
    members: list[Member] = []


MEMBERS = TypeAdapter(list[Member])


def ids(members):
    for member in members:
        if member.ref is not None and not member.ref.endswith("/Users/" + str(member.value)):
            raise SCIMError(400, "Expected a user reference")
    return {member.value for member in members}


def resource(row):
    return {"schemas": [GROUP], **{k: v for k, v in row.items() if v is not None},
            "members": [{"value": str(uid)} for uid in row["members"]]}


async def lookup(conn, gid):
    row = (await query(conn, SELECT + " AND g.id=:gid", gid=gid)).mappings().first()
    if not row:
        raise SCIMError(404, "Unknown group")
    return row


@router.get("")
async def groups(request: Request, conn: Connection):
    return await listing(conn, request, SELECT, {"displayname": "g.display_name", "externalid": "g.external_id"},
                         resource)


@router.get("/{gid}")
async def group(gid: str, conn: Connection):
    return resource(await lookup(conn, UUID(gid)))


def patch(row, body, referenced):
    fields = {"displayName": row["displayName"], "externalId": row["externalId"]}
    members = set(row["members"])
    for action, path, value in operations(body):
        match = re.fullmatch(r'members\[\s*value +eq +"([^"]+)"\s*\]', path, re.I)
        if action == "remove" and match and value is None:
            uid = UUID(match[1])
            referenced.add(uid)
            members.discard(uid)
        elif path.lower() == "members":
            if action == "remove" and value is None:
                members.clear()
                continue
            selected = ids(MEMBERS.validate_python(value))
            referenced.update(selected)
            if action == "add":
                members.update(selected)
            elif action == "replace":
                members = selected
            else:
                members.difference_update(selected)
        elif path in fields and action != "remove":
            fields[path] = value
        else:
            raise SCIMError(400, "Unsupported group operation")
    return Group(**fields, members=[Member(value=uid) for uid in members])


async def check_members(conn, referenced):
    if not referenced:
        return
    count = (await query(conn, """
        SELECT count(*) FROM scim_users s JOIN users u ON u.id=s.user_id
        WHERE NOT u.is_admin AND s.user_id=ANY(CAST(:members AS uuid[]))
    """, members=list(referenced))).scalar_one()
    if count != len(referenced):
        raise SCIMError(400, "Members must reference provisioned users")


async def changed(conn, gid, affected, action):
    await access.refresh(conn, list(affected))
    await audit(conn, None, "scim.group." + action, str(gid))
    await query(conn, "UPDATE scim_status SET last_group_sync=clock_timestamp()")


@router.delete("/{gid}", status_code=204, response_class=Response)
async def delete(gid: str, conn: Connection):
    key = UUID(gid)
    row = await lookup(conn, key)
    await access.drop_group(conn, key)
    await query(conn, "DELETE FROM scim_groups WHERE id=:gid", gid=key)
    await changed(conn, key, row["members"], "delete")
    return Response(status_code=204)


@router.post("", status_code=201)
async def create(request: Request, response: Response, conn: Connection):
    result = await write(conn, request)
    response.headers["Location"] = BASE + "/Groups/" + result["id"]
    return result


@router.put("/{gid}")
@router.patch("/{gid}")
async def update(gid: str, request: Request, conn: Connection):
    return await write(conn, request, UUID(gid))


async def write(conn, request, gid=None):
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError()
    current = await lookup(conn, gid) if gid else None
    previous = set(current["members"]) if current else set()
    referenced = set()
    if request.method == "PATCH":
        group = patch(current, body, referenced)
    else:
        if gid and body.pop("id", str(gid)) != str(gid):
            raise ValueError()
        group = Group.model_validate(body)
    if group.schemas != [GROUP] or not group.displayName.strip():
        raise ValueError()
    members = ids(group.members)
    await check_members(conn, referenced | members)
    fields = dict(name=group.displayName, ext=group.externalId)
    if gid:
        await query(conn, "UPDATE scim_groups SET display_name=:name,external_id=:ext WHERE id=:gid",
                    gid=gid, **fields)
        action = "update"
    else:
        gid = (await query(conn, """
            INSERT INTO scim_groups(display_name,external_id) VALUES (:name,:ext) RETURNING id
        """, **fields)).scalar_one()
        action = "create"
    if previous - members:
        await query(conn, """DELETE FROM scim_members WHERE group_id=:gid
                    AND user_id=ANY(CAST(:removed AS uuid[]))""", gid=gid, removed=list(previous - members))
    if members - previous:
        await query(conn, """INSERT INTO scim_members(group_id,user_id)
                    SELECT :gid, unnest(CAST(:added AS uuid[]))""", gid=gid, added=list(members - previous))
    await changed(conn, gid, previous | members, action)
    return resource(await lookup(conn, gid))
