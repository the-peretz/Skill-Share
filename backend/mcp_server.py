"""Stateless Streamable HTTP MCP, one JSON-RPC message per request."""
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response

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


def tool_spec(name, description, fields):
    schema = {"type": "object", "required": fields, "additionalProperties": False,
              "properties": {field: {"type": "string", "maxLength": 256} for field in fields}}
    return {"name": name, "description": description, "inputSchema": schema,
            "annotations": {"readOnlyHint": name not in ("install", "uninstall")}}


async def contents(user, slug):
    meta, files = await release(user, slug)
    return {"manifest": meta, "files": files}


async def tool(user, name, args):
    slug = args.get("slug")
    if name == "search":
        term = args["query"].casefold()
        return [s for s in await catalog(user, released_only=True)
                if any(term in s[k].casefold() for k in ("slug", "name", "description"))]
    if name == "details":
        return await details(user, slug)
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
        return {k: user[k] for k in ("team_ids", "department_id")}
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
                  "serverInfo": {"name": "skill-share", "version": "0.1.0"}}
    elif method in ("ping", "resources/templates/list"):
        result = {} if method == "ping" else {"resourceTemplates": []}
    elif method == "tools/list":
        result = {"tools": [tool_spec(name, *spec) for name, spec in TOOLS.items()]}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments", {})
        if (not isinstance(name, str) or name not in TOOLS or not isinstance(args, dict)
                or set(args) != set(TOOLS[name][1])
                or any(not isinstance(v, str) or len(v) > 256 or "\x00" in v for v in args.values())):
            return error(-32602, "Invalid tool or arguments")
        try:
            value = await tool(user, name, args)
            result = {"content": [{"type": "text", "text": json.dumps(value)}]}
        except HTTPException as exc:
            result = {"isError": True, "content": [{"type": "text", "text": exc.detail}]}
    elif method == "resources/list":
        result = {"resources": [{"uri": "skill://" + s["slug"], "name": s["name"],
                                  "mimeType": "application/json"}
                                 for s in await catalog(user, released_only=True)]}
    elif method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or not re.fullmatch(r"skill://[a-z0-9-]{1,64}", uri):
            return error(-32602, "Invalid resource URI")
        try:
            value = await contents(user, uri.removeprefix("skill://"))
        except HTTPException:
            return error(-32002, "Resource unavailable")
        result = {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(value)}]}
    else:
        return error(-32601, "Method not found")
    return dict(response, result=result)
