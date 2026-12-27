"""Optional OIDC code flow. Only configured HTTPS endpoints receive requests."""
import asyncio
import base64
import os
import secrets
from urllib.parse import quote_plus, urlencode, urlsplit
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from database import engine
import access
from secret_files import secret
from distribution import public_origin
from identity import (Input, Secret, admin, audit, authenticated, digest, limit,
                      new_session, query)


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


async def active(conn):
    import provider
    config = await provider.current(conn)
    if not config:
        raise HTTPException(404, "OIDC disabled")
    return config


@router.get("/oidc")
async def status():
    import provider
    async with engine.connect() as conn:
        config = await provider.current(conn)
        return {"issuer": config.issuer if config else None}


class Link(Input):
    issuer: str
    subject: str = Field(pattern=r"^[!-~]{1,255}$")


@router.get("/users/{uid}/oidc")
async def linked(uid: UUID, actor=Depends(admin)):
    async with engine.connect() as conn:
        iss = (await active(conn)).issuer
        subject = (await query(conn, """
            SELECT subject FROM oidc_links WHERE user_id=:uid AND issuer=:iss
        """, uid=uid, iss=iss)).scalar()
    return {"issuer": iss, "subject": subject}


@router.put("/users/{uid}/oidc")
async def link(uid: UUID, body: Link, actor=Depends(admin), session=Depends(authenticated)):
    return await change_link(uid, body.subject, actor, session, body.issuer)


@router.delete("/users/{uid}/oidc")
async def unlink(uid: UUID, body: Link, actor=Depends(admin), session=Depends(authenticated)):
    return await change_link(uid, None, actor, session, body.issuer, body.subject)


async def change_link(uid, subject, actor, session, expected, previous=None):
    try:
        async with engine.begin() as conn:
            await access.lock_admin(conn, session)
            iss = (await active(conn)).issuer
            if expected is not None and expected != iss:
                raise HTTPException(409, "Issuer changed")
            target = (await query(conn, "SELECT managed_by FROM users WHERE id=:uid FOR UPDATE", uid=uid)).first()
            if not target:
                raise HTTPException(404, "Unknown account")
            if subject:
                if target.managed_by == "scim":
                    raise HTTPException(409, "Standalone SCIM uses password sign-in")
                # A mode change reserves a link for its old account. Only this
                # explicitly verified administrator action can restore it.
                await query(conn, """DELETE FROM retired_subjects WHERE issuer=:i AND subject=:s
                    AND previous_user=:uid""", i=iss, s=subject, uid=uid)
                if (await query(conn, "SELECT 1 FROM retired_subjects WHERE issuer=:i AND subject=:s",
                                i=iss, s=subject)).first():
                    raise HTTPException(409, "Retired subject")
                await query(conn, "INSERT INTO oidc_links VALUES (:iss,:sub,:uid)",
                            uid=uid, iss=iss, sub=subject)
            else:
                removed = await query(conn, """WITH removed AS (
                    DELETE FROM oidc_links WHERE user_id=:uid AND issuer=:iss AND subject=:old RETURNING issuer,subject)
                    INSERT INTO retired_subjects(issuer,subject) SELECT * FROM removed RETURNING subject""",
                    uid=uid, iss=iss, old=previous)
                if not removed.first():
                    raise HTTPException(409, "Identity changed. Reload before unlinking.")
            await query(conn, "UPDATE installation SET access_revision=access_revision+1")
            await access.revoke(conn, uid)
            await audit(conn, actor["id"], "oidc.link" if subject else "oidc.unlink", str(uid))
            return {"ok": True}
    except IntegrityError:
        raise HTTPException(409, "Account or subject already linked") from None


def flow_secrets():
    return [secrets.token_urlsafe(32) for _ in range(4)]


def authorization(config, state, proof, nonce, verifier):
    import provider
    params = dict(client_id=config.client_id, scope=config.scopes, state=state, nonce=nonce,
                  redirect_uri=provider.callback(), response_type="code", response_mode=config.response_mode,
                  code_challenge_method="S256",
                  code_challenge=base64.urlsafe_b64encode(digest(verifier)).decode().rstrip("="))
    return {"url": config.authorization_url + "?" + urlencode(params), "proof": proof}


@router.post("/oidc/start")
async def start(response: Response):
    await limit("oidc", 60)
    import provider
    state, proof, nonce, verifier = flow_secrets()
    async with engine.connect() as conn:
        checked = await active(conn)
    if not transport:
        try:
            async with asyncio.timeout(5):
                await provider.destination(httpx.URL(checked.authorization_url))
        except provider_errors:
            raise HTTPException(503, "Provider authorization endpoint unavailable") from None
    async with engine.begin() as conn:
        await query(conn, "SELECT id FROM installation FOR SHARE")
        config = await active(conn)
        if config != checked:
            raise HTTPException(409, "Provider changed. Try again.")
        await query(conn, "DELETE FROM oidc_flows WHERE expires<=now()")
        await query(conn, """
            INSERT INTO oidc_flows(state_hash,proof_hash,issuer,nonce,verifier,expires,revision)
            SELECT :s,:p,:iss,:n,:v,now()+interval '5 minutes',access_revision FROM installation
        """, s=digest(state), p=digest(proof), iss=config.issuer, n=nonce, v=verifier)
    response.headers["Cache-Control"] = "no-store"
    return authorization(config, state, proof, nonce, verifier)


class Callback(Input):
    state: Secret
    proof: Secret
    code: str = Field(min_length=1, max_length=8192)


provider_errors = (jwt.PyJWTError, httpx.HTTPError, httpx.InvalidURL, TimeoutError, OSError, ValueError,
                   TypeError, KeyError, AttributeError, OverflowError, RecursionError)


def signing_key(k):
    return (k.get("kid") and k.get("kty") == "RSA" and k.get("use", "sig") == "sig"
            and k.get("alg", "RS256") == "RS256" and "verify" in k.get("key_ops", ["verify"]))


async def verify(config, flow, code):
    import provider
    data = dict(grant_type="authorization_code", code=code, code_verifier=flow.verifier,
                redirect_uri=provider.callback())
    auth = None
    if config.auth_method == "client_secret_basic":
        auth = httpx.BasicAuth(quote_plus(config.client_id), quote_plus(config.client_secret))
    else:
        data.update(client_id=config.client_id, client_secret=config.client_secret)
    async with asyncio.timeout(12):
        token = (await provider.request(config.token_url, data=data, auth=auth))["id_token"]
        kid = jwt.get_unverified_header(token)["kid"]
        if not isinstance(kid, str) or not kid:
            raise ValueError()
        keys = (await provider.request(config.jwks_url))["keys"]
        key, = [jwt.PyJWK(k) for k in keys if k.get("kid") == kid and signing_key(k)]
        if key.key.key_size < 2048:
            raise ValueError()
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=config.issuer, audience=config.client_id,
                            options={"require": ["exp", "iat", "sub", "nonce"], "strict_aud": True})
        if claims["nonce"] != flow.nonce or claims.get("azp", config.client_id) != config.client_id:
            raise ValueError()
        Link(issuer=config.issuer, subject=claims["sub"])
        return claims


@router.post("/oidc/finish")
async def finish(body: Callback, response: Response):
    denied = HTTPException(403, "Sign-in failed. Check the account link or try again.")
    # Consume before exchange, even if the provider rejects the code.
    async with engine.begin() as conn:
        revision = (await query(conn, "SELECT access_revision FROM installation FOR SHARE")).scalar_one()
        config = await active(conn)
        flow = (await query(conn, """
            DELETE FROM oidc_flows WHERE state_hash=:s AND proof_hash=:p AND issuer=:iss
            AND expires>now() RETURNING nonce,verifier,revision,sequence
        """, s=digest(body.state), p=digest(body.proof), iss=config.issuer)).first()
    if not flow or revision != flow.revision:
        raise denied
    try:
        claims = await verify(config, flow, body.code)
    except provider_errors:
        raise denied from None
    async with engine.begin() as conn:
        revision = (await query(conn, "SELECT access_revision FROM installation FOR UPDATE")).scalar_one()
        if revision != flow.revision:
            raise denied
        # A slower response must not undo a later grant removal. The database
        # sequence disambiguates flows with identical second-resolution iat.
        issued = claims["iat"]
        if type(issued) is not int or not 0 < issued < 2**63:
            raise denied
        accepted = (await query(conn, """
            INSERT INTO oidc_watermarks AS previous VALUES (:issuer,:subject,:issued,:seq)
            ON CONFLICT (issuer,subject) DO UPDATE
            SET issued=excluded.issued,sequence=excluded.sequence
            WHERE (previous.issued,previous.sequence) < (excluded.issued,excluded.sequence)
            RETURNING sequence
        """, issuer=claims["iss"], subject=claims["sub"], issued=issued, seq=flow.sequence)).first()
        if not accepted:
            raise denied
        uid = await access.identify(conn, claims)
        if uid:
            await audit(conn, uid, "login", "oidc")
            response.headers["Cache-Control"] = "no-store"
            return await new_session(conn, uid)
    raise denied
