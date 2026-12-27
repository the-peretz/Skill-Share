"""OIDC configuration and isolated test sign-ins for recovery administrators."""
import asyncio
import json
import os
import secrets
import socket
from typing import Literal
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field

import access
import federation
import gateway
from database import engine
from distribution import public_origin
from identity import Input, Secret, audit, digest, query

router = APIRouter(prefix="/api/access/provider")


class Config(Input):
    issuer: str = Field(max_length=1024)
    client_id: str = Field(min_length=1, max_length=512, pattern=r"^[!-~]+$")
    client_secret: str = Field(default="", max_length=4096, repr=False)
    authorization_url: str = Field(max_length=2048)
    token_url: str = Field(max_length=2048)
    jwks_url: str = Field(max_length=2048)
    scopes: str = Field(default="openid", pattern=r"^[!-~]+( [!-~]+)*$", max_length=512)
    response_mode: Literal["query", "fragment"] = "fragment"
    auth_method: Literal["client_secret_basic", "client_secret_post"] = "client_secret_post"

    def public(self):
        return self.model_dump(exclude={"client_secret"})

    def endpoints(self):
        return self.issuer, self.authorization_url, self.token_url, self.jwks_url


class Draft(Config):
    binding_claim: str = Field(default="", pattern=r"^[a-zA-Z0-9_:-]*$", max_length=128)


class EnvironmentTest(Input):
    binding_claim: str = Field(default="", pattern=r"^[a-zA-Z0-9_:-]*$", max_length=128)


class Activation(Input):
    ticket: Secret


def managed():
    return "OIDC_ISSUER" in federation.settings


def callback():
    origin = public_origin(os.getenv("PUBLIC_ORIGIN", ""))
    return origin + "/oidc/callback" if origin else ""


def encrypt(installation, **data):
    payload = json.dumps(dict(provider=str(installation), **data)).encode()
    try:
        return gateway.cipher(create=True).encrypt(payload)
    except (OSError, ValueError):
        raise HTTPException(503, "Check the encryption key and private volume.") from None


def decrypt(installation, ciphertext):
    try:
        data = json.loads(gateway.cipher().decrypt(ciphertext))
        if data.pop("provider", None) != str(installation):
            raise ValueError()
        return data
    except (OSError, ValueError, InvalidToken):
        raise HTTPException(503, "Unable to load provider. Check the encryption key.") from None


async def current(conn):
    if managed():
        return Config(**{k.removeprefix("OIDC_").lower(): v for k, v in federation.settings.items()
                         if k.startswith("OIDC_")})
    row = (await query(conn, "SELECT id,provider_ciphertext FROM installation")).one()
    if row.provider_ciphertext:
        return Config(**decrypt(row.id, row.provider_ciphertext)["active"])


def fingerprint(config):
    if config:
        return digest(json.dumps([managed(), callback(), config.model_dump()], sort_keys=True))


async def change_trust(conn, config):
    await query(conn, """UPDATE installation SET access_revision=access_revision+1,
                         provider_fingerprint=:f""", f=fingerprint(config))
    await query(conn, "DELETE FROM oidc_flows")
    await query(conn, "DELETE FROM provider_tests")
    await query(conn, "DELETE FROM verified_bindings")
    ids = (await query(conn, """SELECT id FROM users WHERE managed_by IN ('combined','oidc')
        OR id IN (SELECT user_id FROM oidc_links) ORDER BY id FOR UPDATE""")).scalars().all()
    for uid in ids:
        if (await query(conn, "SELECT managed_by FROM users WHERE id=:u", u=uid)).scalar() == "oidc":
            await access.apply(conn, uid, "oidc", [], force=True)
        else:
            await access.revoke(conn, uid)


async def initialize(conn):
    previous = (await query(conn, "SELECT provider_fingerprint FROM installation FOR UPDATE")).scalar_one()
    config = await current(conn)
    if previous != fingerprint(config):
        await change_trust(conn, config)


async def destination(url):
    answers = await asyncio.get_running_loop().getaddrinfo(
        url.host, url.port or 443, type=socket.SOCK_STREAM)
    if not answers or not all(gateway.public(row[4][0]) for row in answers):
        raise ValueError()
    return url.copy_with(host=answers[0][4][0])


async def request(endpoint, *, data=None, auth=None):
    url = httpx.URL(endpoint)
    # Use separate clients so distinct hostnames sharing an IP never share TLS sessions.
    target = url if federation.transport else await destination(url)
    async with httpx.AsyncClient(transport=federation.transport, trust_env=False) as client:
        async with client.stream("POST" if data else "GET", target, data=data, auth=auth,
                                 headers={"Host": url.netloc.decode(), "Accept-Encoding": "identity"},
                                 extensions={"sni_hostname": url.host}) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError()
            if response.is_stream_consumed:  # Synthetic transport with a preloaded response.
                raw = response.content
            else:
                raw = bytearray()
                async for part in response.aiter_raw():
                    raw.extend(part)
                    if len(raw) > 1024 * 1024:
                        raise ValueError()
    return json.loads(raw)


async def discover(config):
    for endpoint in config.endpoints():
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None or url.port == 0
                or url.query or url.fragment or url.geturl() != endpoint or "\\" in endpoint
                or any(not 33 <= ord(c) <= 126 for c in endpoint) or str(httpx.URL(endpoint)) != endpoint):
            raise ValueError()
    if not federation.transport:
        for endpoint in config.endpoints():
            await destination(httpx.URL(endpoint))
    metadata = await request(config.issuer.rstrip("/") + "/.well-known/openid-configuration")
    if (tuple(metadata[k] for k in ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri"))
            != config.endpoints() or config.auth_method not in metadata.get(
                "token_endpoint_auth_methods_supported", [config.auth_method])
            or config.response_mode not in metadata.get("response_modes_supported", [config.response_mode])):
        raise ValueError()
    keys = (await request(config.jwks_url))["keys"]
    if not any(jwt.PyJWK(k).key.key_size >= 2048 for k in keys if federation.signing_key(k)):
        raise ValueError()


@router.get("")
async def status(session=Depends(access.recovery)):
    async with engine.connect() as conn:
        config = await current(conn)
        return dict(read_only=managed(), enabled=bool(config), callback=callback(),
                    config=config.public() if config else None)


def candidate(body, active):
    if managed():
        if isinstance(body, Draft) and (body.client_secret or Config(
                **body.model_dump(exclude={"binding_claim"})).public() != active.public()):
            raise HTTPException(409, "Provider managed by operator")
        return active
    if not isinstance(body, Draft):
        raise HTTPException(422, "Enter provider settings")
    config = Config(**body.model_dump(exclude={"binding_claim"}))
    if active and (not config.client_secret or config.client_secret == active.client_secret):
        if config.endpoints() != active.endpoints() or config.client_id != active.client_id:
            raise HTTPException(422, "Replace the secret when changing provider endpoints or client ID")
        config.client_secret = active.client_secret
    if not config.client_secret.strip() or "openid" not in config.scopes.split():
        raise HTTPException(422, "Provide a client secret and the openid scope")
    if len(config.client_secret) >= 8 and any(config.client_secret in v for v in config.public().values()):
        raise HTTPException(422, "Keep the client secret separate from public settings")
    return config


@router.post("/test")
async def test(body: Draft | EnvironmentTest, response: Response, session=Depends(access.recovery)):
    if not callback().startswith("https://"):
        raise HTTPException(422, "Set PUBLIC_ORIGIN to the deployment HTTPS origin")
    async with engine.begin() as conn:
        await access.lock_admin(conn, session)
        policy, revision = await access.read(conn)
        config = candidate(body, await current(conn))
    try:
        async with asyncio.timeout(12):
            await discover(config)
    except federation.provider_errors:
        raise HTTPException(422, "Check public HTTPS endpoints, issuer metadata and RSA signing keys") from None
    state, proof, nonce, verifier = federation.flow_secrets()
    async with engine.begin() as conn:
        await access.lock_admin(conn, session)
        row = (await query(conn, "SELECT id, access_revision FROM installation")).one()
        if revision != row.access_revision:
            raise HTTPException(409, "Configuration changed. Test again.")
        await query(conn, "DELETE FROM provider_tests WHERE expires<=now() OR session_hash=:h", h=session[2])
        sealed = encrypt(row.id, draft=None if managed() else config.model_dump(),
                         fingerprint=fingerprint(config).hex(), claim=body.binding_claim or policy.binding_claim)
        await query(conn, """INSERT INTO provider_tests
            (state_hash,proof_hash,session_hash,revision,candidate,nonce,verifier)
            VALUES (:s,:p,:h,:r,:c,:n,:v)""", s=digest(state), p=digest(proof), h=session[2],
            r=revision, c=sealed, n=nonce, v=verifier)
    response.headers["Cache-Control"] = "no-store"
    return federation.authorization(config, state, proof, nonce, verifier)


async def preview(conn, claims, claim):
    policy, _ = await access.read(conn)
    groups = access.claim_groups(policy, claims)
    binding = claims.get(claim) if claim else None
    if not isinstance(binding, str) or not binding or len(binding) > 255 or "\x00" in binding:
        binding = None
    linked = (await query(conn, """SELECT user_id FROM oidc_links WHERE issuer=:i AND subject=:s""",
                          i=claims["iss"], s=claims["sub"])).scalar()
    bound = (await query(conn, """SELECT s.user_id FROM scim_users s JOIN users u ON u.id=s.user_id
        WHERE s.external_id=:b AND s.directory_active AND u.active AND NOT u.suspended
        AND NOT EXISTS (SELECT FROM oidc_links l WHERE l.user_id=u.id AND
                        (l.issuer<>:i OR l.subject<>:s))""",
        b=binding, i=claims["iss"], s=claims["sub"])).scalar()
    verified = bool(bound and (not linked or linked == bound))
    issues = []
    if claim and not verified:
        issues.append("Signed identifier does not match an active, unambiguous directory account")
    if (await query(conn, "SELECT 1 FROM retired_subjects WHERE issuer=:i AND subject=:s",
                    i=claims["iss"], s=claims["sub"])).first():
        issues.append("Retired subject")
        verified = False
    uid = linked or (bound if policy.mode == "combined" and verified and claim == policy.binding_claim else None)
    if uid:
        user = (await query(conn, "SELECT active,suspended,managed_by FROM users WHERE id=:u", u=uid)).one()
        if user.managed_by == "local":
            issues.append("Local grants retained")
        if not user.active or user.suspended:
            issues.append("Account disabled")
    elif policy.mode == "oidc" and policy.create_users:
        email = claims.get("email")
        if (claims.get("email_verified") is not True or not isinstance(email, str)
                or "@" not in email or "\x00" in email or len(email) > 254):
            issues.append("Verified email required for creation")
        elif (await query(conn, "SELECT 1 FROM users WHERE email=:e", e=email.lower().strip())).first():
            issues.append("Email already in use")
    else:
        issues.append("No account link")
    values = groups
    if policy.mode in ("combined", "scim"):
        values = await access.groups_for(conn, uid) if uid else []
    grants, reason = access.resolve(policy, values)
    if not grants and policy.mode != "manual":
        issues.append(reason)
    matched = sorted({r.group for r in policy.rules if isinstance(values, list) and r.group in values})
    return dict(mode=policy.mode, prospective=bool(issues or not uid), grants=grants, matched=matched, issues=issues, binding_verified=verified,
                claims=dict(subject=True, email=bool(claims.get("email")),
                            email_verified=claims.get("email_verified") is True,
                            groups=isinstance(groups, list), binding=bool(binding)))


async def record_binding(conn, config, claim):
    if claim:
        await query(conn, """INSERT INTO verified_bindings (issuer,client_id,claim)
            VALUES (:i,:c,:b) ON CONFLICT DO NOTHING""", i=config.issuer, c=config.client_id, b=claim)


@router.post("/finish")
async def finish(body: federation.Callback, response: Response, session=Depends(access.recovery)):
    denied = HTTPException(403, "Provider test failed or expired. Test again.")
    async with engine.begin() as conn:
        await access.lock_admin(conn, session)
        row = (await query(conn, "SELECT id,access_revision FROM installation")).one()
        flow = (await query(conn, """DELETE FROM provider_tests
            WHERE state_hash=:s AND proof_hash=:p AND session_hash=:h AND NOT tested AND expires>now()
            RETURNING *""", s=digest(body.state), p=digest(body.proof), h=session[2])).first()
        if not flow or row.access_revision != flow.revision:
            raise denied
        data = decrypt(row.id, flow.candidate)
        config = await current(conn) if managed() else Config(**data["draft"])
        if fingerprint(config).hex() != data["fingerprint"]:
            raise denied
    try:
        claims = await federation.verify(config, flow, body.code)
    except federation.provider_errors:
        raise denied from None
    async with engine.begin() as conn:
        await access.lock_admin(conn, session)
        if (await query(conn, "SELECT access_revision FROM installation")).scalar_one() != flow.revision:
            raise denied
        report = await preview(conn, claims, data["claim"])
        claim = data["claim"] if report["binding_verified"] else ""
        if config == await current(conn):
            await record_binding(conn, config, claim)
        if not managed():
            ticket = secrets.token_urlsafe(32)
            sealed = encrypt(row.id, tested=config.model_dump(), claim=claim, callback=callback())
            await query(conn, """INSERT INTO provider_tests
                (state_hash,proof_hash,session_hash,revision,candidate,nonce,verifier,tested)
                VALUES (:s,:p,:h,:r,:c,'','',true)""", s=digest(ticket), p=flow.proof_hash,
                h=session[2], r=flow.revision, c=sealed)
            report["ticket"] = ticket
        await audit(conn, session[1]["id"], "oidc.test", "verified")
    response.headers["Cache-Control"] = "no-store"
    return report


async def writable(conn, session):
    await access.lock_admin(conn, session)
    if managed():
        raise HTTPException(409, "Provider managed by operator")


@router.post("/activate")
async def activate(body: Activation, session=Depends(access.recovery)):
    async with engine.begin() as conn:
        await writable(conn, session)
        row = (await query(conn, """SELECT i.id,t.candidate FROM installation i JOIN provider_tests t
            ON i.access_revision=t.revision WHERE t.state_hash=:s AND t.session_hash=:h
            AND t.tested AND t.expires>now()""", s=digest(body.ticket), h=session[2])).first()
        if not row:
            raise HTTPException(409, "Provider test expired or configuration changed. Test again.")
        data = decrypt(row.id, row.candidate)
        if data["callback"] != callback():
            raise HTTPException(409, "Callback changed. Test again.")
        config = Config(**data["tested"])
        await query(conn, "UPDATE installation SET provider_ciphertext=:c", c=encrypt(row.id, active=data["tested"]))
        await change_trust(conn, config)
        await record_binding(conn, config, data["claim"])
        await audit(conn, session[1]["id"], "oidc.activate", "provider")
        return {"saved": True}


@router.delete("", status_code=204)
async def disable(session=Depends(access.recovery)):
    async with engine.begin() as conn:
        await writable(conn, session)
        await query(conn, "UPDATE installation SET provider_ciphertext=NULL")
        await change_trust(conn, None)
        await audit(conn, session[1]["id"], "oidc.disable", "provider")
