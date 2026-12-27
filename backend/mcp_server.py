"""Stateless Streamable HTTP MCP, one JSON-RPC message per request."""
import json
import re

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError

import authoring
import gateway
import connectors
import identity
import marketplace
from database import engine
from distribution import details, installs, release, subscribe
from identity import mcp_user, query
from marketplace import catalog

router = APIRouter()
PROTOCOLS = ("2025-06-18", "2025-03-26")
TOOLS = {
    "search": ("Search released skills by slug, name or description.", ["query"]),
    "details": ("Read skill metadata and released history.", ["slug"]),
    "versions": ("List released versions newest first.", ["slug"]),
    "files": ("Read the current release manifest and all files.", ["slug"]),
    "diff": ("Compare changed files between two released version numbers.", ["slug", "before", "after"]),
    "teams": ("List accessible teams.", []),
    "memberships": ("Read your team and department memberships.", []),
    "installs": ("List your subscribed skills.", []),
    "install": ("Subscribe your account to a skill for CLI sync.", ["slug"]),
    "uninstall": ("Remove your subscription. Local files remain.", ["slug"]),
}


class Version(identity.Input):
    slug: str = marketplace.Submission.model_fields["slug"]
    version_id: UUID


class Decision(Version, marketplace.Review):
    pass


class Target(identity.Input):
    slug: str = marketplace.Submission.model_fields["slug"]


class Removal(Target, marketplace.Confirmation):
    pass


WORKFLOWS = {
    "authored": ("List my visible skills and latest checks.", identity.Input),
    "scan": ("Run a static preflight on submitted files.", marketplace.Package),
    "propose": ("Request cases, resource planning, generation or repair from the model.", authoring.Proposal),
    "skill_audit": ("Read up to 500 audit events for one skill.", Target),
    "delete_preview": ("Show the confirmation required to permanently delete every version.", Target),
    "delete_skill": ("Permanently delete every version after explicit confirmation.", Removal),
    "submit": ("Submit a skill or a new version of your skill for checks.", marketplace.Submission),
    "inspect": ("Inspect a version including its files and evaluation cases.", Version),
    "status": ("Read check results, review decision and release status.", Version),
    "retry": ("Retry failed checks on your latest pending version.", Version),
    "assist": ("Send text to the configured AI model for drafting or feedback.", connectors.Assistance),
    "pending": ("List current pending versions across the installation.", identity.Input),
    "review": ("Approve or reject a pending version. Approval can publish it.", Decision),
    "audit": ("Read the latest 500 audit events.", identity.Input),
}


def reviewer(user):
    return user["is_admin"] and "reviewer" in user["mcp_scopes"]


def permissions(user):
    allowed = set()
    if "author" in user["mcp_scopes"]:
        allowed.update(("authored", "scan", "submit", "inspect", "status", "retry"))
        if gateway.active:
            allowed.update(("assist","propose"))
    if reviewer(user):
        allowed.update(("skill_audit", "pending", "inspect", "status", "review", "audit"))
    if user["is_admin"] and "delete" in user["mcp_scopes"]:
        allowed.update(("delete_preview","delete_skill"))
    return allowed


def tool_spec(name, description, fields):
    if name in WORKFLOWS:
        schema = fields.model_json_schema()
    else:
        schema = {"type": "object", "required": fields, "additionalProperties": False,
                  "properties": {field: {"type": "string", "maxLength": 256} for field in fields}}
    writes = ("delete_skill", "propose", "install", "uninstall", "submit", "retry", "review", "assist")
    return {"name": name, "description": description, "inputSchema": schema,
            "annotations": {"readOnlyHint": name not in writes}}


async def pending(user):
    await identity.admin(user)
    return [s for s in await catalog(user) if s["latest"]["status"] == "pending"]


async def workflow(user, name, args):
    if name not in permissions(user):
        raise HTTPException(403, "MCP permission required")
    body = WORKFLOWS[name][1].model_validate(args)
    # Keep portal manager and administrator powers out of MCP author grants.
    author = dict(user, is_admin=False, managed_team_ids=[], managed_department_id=None, managed_department_ids=[])
    if name == "authored":
        return [s for s in await catalog(author) if s["owner_id"] == author["id"]]
    if name == "scan":
        return await marketplace.preflight(body, author)
    if name == "propose":
        return await authoring.propose(body, author)
    if name == "skill_audit":
        async with engine.connect() as conn:
            rows = await query(conn, "SELECT * FROM audit_events WHERE skill=:slug ORDER BY id DESC LIMIT 500",
                               slug=body.slug)
            return jsonable_encoder([dict(row) for row in rows.mappings()])
    if name == "delete_preview":
        return await marketplace.preview_deletion(body.slug, await identity.admin(user))
    if name == "delete_skill":
        return await marketplace.delete_skill(body.slug, body, await identity.admin(user))
    if name == "submit":
        return await marketplace.submit(body, author)
    if name == "retry":
        return await marketplace.retry(body.slug, body.version_id, author)
    if name == "assist":
        return await connectors.assist(body, author)
    if name in ("status", "inspect"):
        actor = user if reviewer(user) else author
        version = await marketplace.visible_version(actor, body.slug, body.version_id, released_only=False)
        if name == "inspect":
            _, files, cases = await marketplace.package(body.version_id)
            await identity.record_read(user, body.slug, "skill.view", version["version"], "mcp")
            return dict(version, files=files, cases=cases)
        return version
    if name == "pending":
        return await pending(user)
    if name == "review":
        return await marketplace.review(body.slug, body.version_id, body, await identity.admin(user))
    if name == "audit":
        events = await identity.events(await identity.admin(user))
        return jsonable_encoder([dict(event) for event in events])
    raise HTTPException(400, "Unknown tool")


async def resource(user, uri):
    if uri == "skill-share://identity":
        profile = {k: v for k, v in user.items() if k != "mcp_scopes"}
        return dict(profile, scopes=user["mcp_scopes"])
    if uri == "skill-share://catalog":
        return await catalog(user, released_only=True)
    if uri == "skill-share://pending":
        if not reviewer(user):
            raise HTTPException(403, "Reviewer required")
        return await pending(user)
    return await contents(user, uri.removeprefix("skill://"))


async def contents(user, slug):
    meta, files = await release(user, slug)
    await identity.record_read(user, slug, "skill.download", meta["version"], "mcp")
    return {"manifest": meta, "files": files}


async def tool(user, name, args):
    slug = args.get("slug")
    if name == "search":
        term = args["query"].casefold()
        return [s for s in await catalog(user, released_only=True)
                if any(term in s[k].casefold() for k in ("slug", "name", "description"))]
    if name == "details":
        item = await details(user, slug)
        await identity.record_read(user, slug, "skill.view", item["latest"]["version"], "mcp")
        return item
    if name == "versions":
        return (await details(user, slug))["versions"]
    if name == "files":
        return await contents(user, slug)
    if name == "diff":
        _, old = await release(user, slug, args["before"])
        _, new = await release(user, slug, args["after"])
        return {p: {"old": old.get(p), "new": new.get(p)} for p in sorted(old.keys() | new.keys())
                if old.get(p) != new.get(p)}
    if name == "teams":
        async with engine.connect() as conn:
            teams = await query(conn, "SELECT id::text, name FROM teams ORDER BY name")
            return [dict(t) for t in teams.mappings() if user["is_admin"] or t["id"] in user["team_ids"]]
    if name == "memberships":
        return {k: user[k] for k in ("team_ids", "department_id", "department_ids", "managed_department_ids")}
    if name == "installs":
        return await installs(user)
    if name in ("install", "uninstall"):
        return await subscribe(user, slug, name == "install")
    raise HTTPException(400, "Unknown tool")


@router.post("/mcp")
async def endpoint(request: Request, user=Depends(mcp_user)):
    if "origin" in request.headers:
        raise HTTPException(403, "Native clients only")
    response = {"jsonrpc": "2.0", "id": None}

    def error(code, message):
        return dict(response, error={"code": code, "message": message})

    try:
        body = await request.json()
    except ValueError:
        return error(-32700, "Parse error")
    if (not isinstance(body, dict) or body.get("jsonrpc") != "2.0"
            or not isinstance(body.get("method"), str)
            or ("id" in body and type(body["id"]) not in (int, str))):
        return error(-32600, "Invalid request")
    if "id" not in body:
        return Response(status_code=202)
    response["id"] = body["id"]
    method = body["method"]
    params = body.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Invalid params")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {}, "resources": {}},
                  "serverInfo": {"name": "skill-share", "version": "0.2.0"}}
    elif method in ("ping", "resources/templates/list"):
        result = {} if method == "ping" else {"resourceTemplates": []}
    elif method == "tools/list":
        available = permissions(user)
        result = {"tools": [tool_spec(name, *spec) for name, spec in (TOOLS | WORKFLOWS).items()
                            if name in TOOLS or name in available]}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(args, dict):
            return error(-32602, "Invalid tool or arguments")
        try:
            if name in WORKFLOWS:
                value = await workflow(user, name, args)
            elif (name in TOOLS and set(args) == set(TOOLS[name][1])
                  and all(isinstance(v, str) and len(v) <= 256 and "\x00" not in v for v in args.values())):
                value = await tool(user, name, args)
            else:
                return error(-32602, "Invalid tool or arguments")
            result = {"content": [{"type": "text", "text": json.dumps(value)}]}
        except ValidationError:
            result = {"isError": True, "content": [{"type": "text", "text": "Invalid tool arguments"}]}
        except HTTPException as exc:
            result = {"isError": True, "content": [{"type": "text", "text": exc.detail}]}
    elif method == "resources/list":
        result = {"resources": [{"uri": "skill://" + s["slug"], "name": s["name"],
                                  "mimeType": "application/json"}
                                 for s in await catalog(user, released_only=True)]}
        extras = {"identity": "My profile and device permissions", "catalog": "Released skills"}
        if reviewer(user):
            extras["pending"] = "Pending submissions"
        result["resources"].extend({"uri": "skill-share://" + key, "name": title,
                                    "mimeType": "application/json"} for key, title in extras.items())
    elif method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or not re.fullmatch(r"skill://[a-z0-9-]{1,64}|skill-share://(identity|catalog|pending)", uri):
            return error(-32602, "Invalid resource URI")
        try:
            value = await resource(user, uri)
        except HTTPException:
            return error(-32002, "Resource unavailable")
        result = {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(value)}]}
    else:
        return error(-32601, "Method not found")
    return dict(response, result=result)
