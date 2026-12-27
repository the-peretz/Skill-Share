"""Optional OIDC code flow. Only configured HTTPS endpoints receive requests."""
import asyncio
import base64
import os
import secrets
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from database import engine
from secret_files import secret
from distribution import public_origin
from identity import (Input, Secret, admin, audit, authenticated, digest, limit,
                      lock_portal_session, new_session, query)


router = APIRouter(prefix="/api")
settings = {}
transport = None  # injectable HTTP transport for the synthetic issuer


def configure():
    settings.clear()
    for integration in ("OIDC", "SCIM"):
        flag = os.getenv(integration + "_ENABLED", "").lower()
        if flag in {"false", "", "0"}:
            continue
        if flag not in {"true", "1"}:
            raise ValueError(f"Set {integration}_ENABLED to true or false")
        if integration == "SCIM":
            token = secret("SCIM_TOKEN")
            if not (token.isascii() and token.isprintable() and 43 <= len(token) <= 256
                    and " " not in token and len(set(token)) >= 12):
                raise ValueError("Generate SCIM_TOKEN with secrets.token_urlsafe(32) or disable SCIM")
            settings["SCIM_TOKEN"] = digest(token)
            continue
        for key in ("PUBLIC_ORIGIN", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_ISSUER",
                    "OIDC_AUTHORIZATION_URL", "OIDC_TOKEN_URL", "OIDC_JWKS_URL"):
            value = secret(key) if key == "OIDC_CLIENT_SECRET" else os.getenv(key, "")
            if not value.strip():
                raise ValueError(f"Set {key} or disable OIDC")
            if key == "PUBLIC_ORIGIN":
                value = public_origin(value)
            if key.endswith(("_URL", "_ISSUER")):
                try:
                    url = urlsplit(value)
                    if (url.scheme != "https" or not url.hostname or url.username is not None
                            or url.port == 0 or url.query or url.fragment or url.geturl() != value
                            or "\\" in value or any(c.isspace() for c in value)):
                        raise ValueError()
                except ValueError:
                    raise ValueError(f"Set {key} to an HTTPS URL without credentials, query or fragment") from None
            settings[key] = value


def issuer():
    if "OIDC_ISSUER" not in settings:
        raise HTTPException(404, "OIDC disabled")
    return settings["OIDC_ISSUER"]


@router.get("/oidc")
async def status():
    return {"issuer": settings.get("OIDC_ISSUER")}


class Link(Input):
    issuer: str
    subject: str = Field(pattern=r"^[!-~]{1,255}$")


@router.get("/users/{uid}/oidc")
async def linked(uid: UUID, actor=Depends(admin)):
    async with engine.connect() as conn:
        subject = (await query(conn, """
            SELECT subject FROM oidc_links WHERE user_id=:uid AND issuer=:iss
        """, uid=uid, iss=issuer())).scalar()
    return {"issuer": issuer(), "subject": subject}


@router.put("/users/{uid}/oidc")
async def link(uid: UUID, body: Link, actor=Depends(admin), session=Depends(authenticated)):
    if body.issuer != issuer():
        raise HTTPException(409, "Issuer changed")
    return await change_link(uid, body.subject, actor, session)


@router.delete("/users/{uid}/oidc")
async def unlink(uid: UUID, actor=Depends(admin), session=Depends(authenticated)):
    return await change_link(uid, None, actor, session)


async def revoke(conn, uid):
    await query(conn, "DELETE FROM sessions WHERE user_id=:uid", uid=uid)
    await query(conn, "DELETE FROM devices WHERE user_id=:uid", uid=uid)


async def change_link(uid, subject, actor, session):
    iss = issuer()
    try:
        async with engine.begin() as conn:
            await query(conn, "SELECT id FROM installation FOR UPDATE")
            await lock_portal_session(conn, actor["id"], session[2])
            if not (await query(conn, "SELECT id FROM users WHERE id=:uid FOR UPDATE", uid=uid)).first():
                raise HTTPException(404, "Unknown account")
            if subject:
                await query(conn, "INSERT INTO oidc_links VALUES (:iss,:sub,:uid)",
                            uid=uid, iss=iss, sub=subject)
            else:
                await query(conn, "DELETE FROM oidc_links WHERE user_id=:uid AND issuer=:iss",
                            uid=uid, iss=iss)
            await revoke(conn, uid)
            await audit(conn, actor["id"], "oidc.link" if subject else "oidc.unlink", str(uid))
            return {"ok": True}
    except IntegrityError:
        raise HTTPException(409, "Account or subject already linked") from None


def redirect_uri():
    return settings["PUBLIC_ORIGIN"] + "/oidc/callback"


@router.post("/oidc/start")
async def start(response: Response):
    iss = issuer()
    await limit("oidc", 60)
    state, proof, nonce, verifier = [secrets.token_urlsafe(32) for _ in range(4)]
    async with engine.begin() as conn:
        await query(conn, "DELETE FROM oidc_flows WHERE expires<=now()")
        await query(conn, """
            INSERT INTO oidc_flows VALUES (:s,:p,:iss,:n,:v,now()+interval '5 minutes')
        """, s=digest(state), p=digest(proof), iss=iss, n=nonce, v=verifier)
    params = dict(client_id=settings["OIDC_CLIENT_ID"], scope="openid", state=state, nonce=nonce,
                  redirect_uri=redirect_uri(), response_type="code", response_mode="fragment",
                  code_challenge_method="S256",
                  code_challenge=base64.urlsafe_b64encode(digest(verifier)).decode().rstrip("="))
    response.headers["Cache-Control"] = "no-store"
    return {"url": settings["OIDC_AUTHORIZATION_URL"] + "?" + urlencode(params), "proof": proof}


class Callback(Input):
    state: Secret
    proof: Secret
    code: str = Field(min_length=1, max_length=8192)


async def verify(flow, code):
    client_id = settings["OIDC_CLIENT_ID"]
    async with asyncio.timeout(12), httpx.AsyncClient(transport=transport, trust_env=False) as client:
        response = await client.post(settings["OIDC_TOKEN_URL"], data={
            "grant_type": "authorization_code", "code": code, "code_verifier": flow.verifier,
            "client_id": client_id, "client_secret": settings["OIDC_CLIENT_SECRET"],
            "redirect_uri": redirect_uri(),
        })
        token = response.raise_for_status().json()["id_token"]
        kid = jwt.get_unverified_header(token)["kid"]
        if not isinstance(kid, str) or not kid:
            raise ValueError()
        keys = (await client.get(settings["OIDC_JWKS_URL"])).raise_for_status().json()["keys"]
        key, = [jwt.PyJWK(k) for k in keys if k.get("kid") == kid and k.get("kty") == "RSA"
                and k.get("use", "sig") == "sig" and k.get("alg", "RS256") == "RS256"]
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer(), audience=client_id,
                            options={"require": ["exp", "iat", "sub", "nonce"], "strict_aud": True})
        if claims["nonce"] != flow.nonce or claims.get("azp", client_id) != client_id:
            raise ValueError()
        return Link(issuer=issuer(), subject=claims["sub"]).subject


@router.post("/oidc/finish")
async def finish(body: Callback, response: Response):
    iss = issuer()
    denied = HTTPException(403, "Sign-in failed. Check the account link or try again.")
    # Consume before exchange, even if the provider rejects the code.
    async with engine.begin() as conn:
        flow = (await query(conn, """
            DELETE FROM oidc_flows WHERE state_hash=:s AND proof_hash=:p AND issuer=:iss
            AND expires>now() RETURNING nonce,verifier
        """, s=digest(body.state), p=digest(body.proof), iss=iss)).first()
    if not flow:
        raise denied
    try:
        subject = await verify(flow, body.code)
    except (jwt.PyJWTError, httpx.HTTPError, TimeoutError, ValueError, TypeError,
            KeyError, AttributeError, OverflowError):
        raise denied from None
    async with engine.begin() as conn:
        uid = (await query(conn, """
            SELECT u.id FROM users u JOIN oidc_links l ON l.user_id=u.id
            WHERE u.active AND l.issuer=:iss AND l.subject=:sub FOR UPDATE OF u, l
        """, iss=iss, sub=subject)).scalar()
        if not uid:
            raise denied
        await audit(conn, uid, "login", "oidc")
        response.headers["Cache-Control"] = "no-store"
        return await new_session(conn, uid)
