"""Optional public MCP client, authorization code grant with mandatory S256."""
import os
import re
import secrets
from urllib.parse import parse_qsl, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from oauthlib.common import add_params_to_uri
from oauthlib.oauth2.rfc6749.grant_types.authorization_code import code_challenge_method_s256

from database import engine
from distribution import PUBLIC_ORIGIN as origin, public_origin
from identity import Input, audit, authenticated, digest, limit, lock_portal_session, query

router = APIRouter()
resource = origin + "/mcp"
scopes = ["mcp", "author", "reviewer"]
client = redirect = ""
registration = None
private = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def configure():
    global client, redirect, registration
    client = os.getenv("MCP_OAUTH_CLIENT_ID", "")
    redirect = os.getenv("MCP_OAUTH_REDIRECT_URI", "")
    registration = None
    if not (client or redirect):
        return
    uri = urlsplit(redirect)
    if (not origin or not re.fullmatch(r"[A-Za-z0-9._~-]{1,128}", client)
            or not public_origin(f"{uri.scheme}://{uri.netloc}")
            or uri.query or uri.fragment or uri.geturl() != redirect
            or not re.fullmatch(r"[A-Za-z0-9._~/-]*", uri.path)
            or any(part in (".", "..") for part in uri.path.split("/"))):
        raise ValueError("Set PUBLIC_ORIGIN, MCP_OAUTH_CLIENT_ID and a fixed HTTPS or loopback callback")
    registration = digest("\n".join((resource, client, redirect)))
    return registration


def enabled():
    if not registration:
        raise HTTPException(404, "MCP OAuth disabled")


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def protected():
    enabled()
    return dict(resource=resource, authorization_servers=[origin], scopes_supported=["mcp"],
                bearer_methods_supported=["header"])


@router.get("/.well-known/oauth-authorization-server")
async def metadata():
    enabled()
    return dict(issuer=origin, authorization_endpoint=origin + "/oauth/authorize",
                token_endpoint=origin + "/api/oauth/token", response_types_supported=["code"],
                grant_types_supported=["authorization_code"], code_challenge_methods_supported=["S256"],
                token_endpoint_auth_methods_supported=["none"], scopes_supported=scopes)


def parameters(raw):
    if len(raw) > 8192:
        raise ValueError
    fields = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=16)
    values = dict(fields)
    if (len(fields) != len(values) or values.get("client_id") != client
            or values.get("redirect_uri") != redirect or values.get("resource") != resource):
        raise ValueError
    return values


def authorization(raw):
    enabled()
    try:
        values = parameters(raw)
        requested = values.setdefault("scope", "mcp").split(" ")
        if (values.get("response_type") == "code" and values.get("code_challenge_method") == "S256"
                and re.fullmatch(r"[A-Za-z0-9_-]{43}", values.get("code_challenge", ""))
                and re.fullmatch(r"[ -~]{1,1024}", values.get("state", ""))
                and "mcp" in requested and set(requested) <= set(scopes)
                and len(set(requested)) == len(requested)):
            return values
    except ValueError:
        pass
    raise HTTPException(400, "Invalid OAuth authorization request")


class Consent(Input):
    query: str
    allow: bool


@router.get("/api/oauth/request")
async def review(request: Request):
    values = authorization(request.url.query)
    return dict(client=client, callback=redirect, scopes=values["scope"].split())


@router.post("/api/oauth/consent")
async def consent(body: Consent, session=Depends(authenticated)):
    values = authorization(body.query)
    audience, user, portal = session
    requested = values["scope"].split()
    if audience != "portal" or (body.allow and "reviewer" in requested and not user["is_admin"]):
        raise HTTPException(403, "Permission denied")
    await limit("oauth:" + user["id"], 20)
    async with engine.begin() as conn:
        await query(conn, "SELECT id FROM users WHERE id=:uid FOR UPDATE", uid=user["id"])
        await lock_portal_session(conn, user["id"], portal)
        await query(conn, "DELETE FROM oauth_codes WHERE expires <= now()")
        if body.allow:
            code = secrets.token_urlsafe()
            await query(conn, """
                INSERT INTO oauth_codes (digest, portal, registration, challenge, scopes)
                VALUES (:digest, :portal, :registration, :challenge, :scopes)
            """, digest=digest(code), portal=portal, registration=registration,
                        challenge=values["code_challenge"], scopes=requested)
            result = {"code": code}
        else:
            result = {"error": "access_denied"}
        await audit(conn, user["id"], "oauth.approve" if body.allow else "oauth.deny", values["scope"], client=client)
    result["state"] = values["state"]
    return JSONResponse(dict(redirect_uri=add_params_to_uri(redirect, result)), headers=private)


@router.post("/api/oauth/token")
async def token(request: Request):
    enabled()
    await limit("oauth-token", 120)
    try:
        if request.headers.get("content-type", "").split(";")[0].lower() != "application/x-www-form-urlencoded":
            raise ValueError
        values = parameters((await request.body()).decode("ascii"))
        if (values.get("grant_type") != "authorization_code" or "scope" in values
                or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", values.get("code_verifier", ""))):
            raise ValueError
    except ValueError:
        return JSONResponse({"error": "invalid_request"}, 400, headers=private)

    invalid = JSONResponse({"error": "invalid_grant"}, 400, headers=private)
    key = digest(values.get("code", ""))
    async with engine.begin() as conn:
        # Lock accounts first, then re-read approval after any concurrent directory change.
        uid = (await query(conn, """
            SELECT u.id FROM oauth_codes c JOIN sessions s ON s.digest=c.portal
            JOIN users u ON u.id=s.user_id WHERE c.digest=:key AND u.active AND u.granted
                AND NOT u.suspended FOR UPDATE OF u
        """, key=key)).scalar()
        if not uid:
            return invalid
        grant = (await query(conn, """
            SELECT c.*, least(s.expires, clock_timestamp()+interval '1 hour') AS deadline
            FROM oauth_codes c JOIN sessions s ON s.digest=c.portal
            WHERE c.digest=:key AND c.registration=:registration AND c.expires>clock_timestamp()
              AND s.expires>clock_timestamp() AND s.audience='portal' AND s.user_id=:uid FOR UPDATE
        """, key=key, registration=registration, uid=uid)).first()
        if not grant or not code_challenge_method_s256(values["code_verifier"], grant.challenge):
            return invalid
        await query(conn, "DELETE FROM oauth_codes WHERE digest=:key", key=key)
        access = secrets.token_urlsafe()
        expires = (await query(conn, """
            INSERT INTO sessions (digest,user_id,audience,expires,mcp_scopes,oauth_registration,oauth_portal)
            VALUES (:key,:uid,'mcp',:deadline,:scopes,:registration,:portal)
            RETURNING floor(extract(epoch FROM expires-clock_timestamp()))::integer
        """, key=digest(access), uid=uid, deadline=grant.deadline, registration=registration,
                    portal=grant.portal, scopes=[s for s in grant.scopes if s != "mcp"])).scalar_one()
        await audit(conn, uid, "oauth.exchange", " ".join(grant.scopes), client=client)
    return JSONResponse(dict(access_token=access, token_type="Bearer", expires_in=expires,
                             scope=" ".join(grant.scopes)), headers=private)
