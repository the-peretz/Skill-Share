"""Run a synthetic identity provider and SCIM client against disposable PostgreSQL."""
import os
import sys


async def exercise():
    import base64
    import hashlib
    import secrets
    import time
    from urllib.parse import parse_qs, urlsplit
    from unittest.mock import patch

    import httpx
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from app import app
    import federation
    from database import engine
    from identity import digest, query

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    issuer = "https://id.example.org"
    config = dict(OIDC_ENABLED="true", OIDC_ISSUER=issuer, OIDC_CLIENT_ID="portal",
                  OIDC_CLIENT_SECRET=secrets.token_hex(), OIDC_AUTHORIZATION_URL=issuer + "/authorize",
                  OIDC_TOKEN_URL=issuer + "/token", OIDC_JWKS_URL=issuer + "/keys",
                  PUBLIC_ORIGIN="https://portal.example.org")
    token = secrets.token_urlsafe(48)
    scim = dict(SCIM_ENABLED="true", SCIM_TOKEN=token)
    for settings in [config, scim, {}]:
        with patch.dict(os.environ, settings, clear=True):
            federation.configure()
    for settings in [dict(OIDC_ENABLED="true"), dict(scim, SCIM_TOKEN="short")]:
        with patch.dict(os.environ, settings, clear=True):
            try:
                federation.configure()
            except ValueError:
                continue
            raise AssertionError("Accepted incomplete configuration")
    federation.configure()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def call(path, body=None, auth=None, status=200, method=None):
        headers = {"Authorization": "Bearer " + auth} if auth else {}
        if path.startswith("/scim"):
            headers["Content-Type"] = "application/scim+json"
        r = await client.request(method or ("POST" if body else "GET"), path, json=body, headers=headers)
        assert r.status_code == status, (path, r.status_code, status)
        return r.json() if r.content else None

    users = "/scim/v2/Users"
    assert not (await call("/api/oidc"))["issuer"]
    await call("/api/oidc/start", method="POST", status=404)
    await call(users, auth=token, status=404)
    os.environ.update(config, **scim)
    federation.configure()
    secret = secrets.token_urlsafe()
    async with engine.begin() as conn:
        await query(conn, "UPDATE installation SET setup_digest=:d, setup_expires=now()+interval '1 minute'",
                    d=digest(secret))
    owner = await call("/api/setup", dict(email="admin@example.org", name="Admin",
                                          password=secrets.token_urlsafe(), token=secret))
    admin = owner["token"]
    await call(users, auth=admin, status=401)
    await call(users + "/" + owner["user"]["id"], auth=token, status=404)
    data = dict(userName="member@example.org", displayName="Member", externalId="123")
    await call(users, dict(data, is_admin=True), token, 400)
    user = await call(users, data, token, 201)
    await call(users, data, token, 409)
    await call("/scim/v2/Groups", auth=token)
    await call("/api/access/policy", auth=admin)
    await directory_exercise(call, token, admin, user)
    path = users + "/" + user["id"]
    assert (await call(users + '?filter=userName eq "member@example.org"', auth=token))["Resources"] == [user]
    assert (await call(path, data, token, method="PUT"))["id"] == user["id"]

    def provider(request):
        if "well-known" in request.url.path:
            return httpx.Response(200, json=dict(issuer=issuer, authorization_endpoint=issuer+"/authorize",
                    token_endpoint=issuer+"/token", jwks_uri=issuer+"/keys"))
        if request.url.path == "/keys":
            return httpx.Response(200, json={"keys": [dict(jwk, kid="1")]})
        assert str(request.url) == config["OIDC_TOKEN_URL"]
        params = parse_qs(request.content.decode())
        challenge = hashlib.sha256(params["code_verifier"][0].encode()).digest()
        assert base64.urlsafe_b64encode(challenge).decode().rstrip("=") == flow["code_challenge"][0]
        signed = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "1"})
        return httpx.Response(200, json={"id_token": signed})

    async def login(status, expired=False, deferred=False, resume=None, **override):
        nonlocal flow, claims
        if resume:
            flow, claims, body = resume
            return await call("/api/oidc/finish", body, status=status)
        start = await call("/api/oidc/start", method="POST")
        flow = parse_qs(urlsplit(start["url"]).query)
        assert flow["response_mode"] == ["fragment"] and flow["code_challenge_method"] == ["S256"]
        assert config["OIDC_CLIENT_SECRET"] not in start["url"]
        now = int(time.time())
        claims = dict(iss=issuer, sub="member", aud="portal", iat=now, exp=now + 60,
                      nonce=flow["nonce"][0], email=data["userName"], is_admin=True)
        claims.update(override)
        body = dict(state=flow["state"][0], code="synthetic", proof=start["proof"])
        if deferred:
            return flow, claims, body
        callback = "/api/oidc/finish"
        await call(callback, dict(body, proof="wrong"), status=403)
        if expired:
            async with engine.begin() as conn:
                await query(conn, "UPDATE oidc_flows SET expires=now()")
        result = await call(callback, body, status=status)
        await call(callback, body, status=403)
        return result.get("token")

    flow = claims = None
    link = "/api/users/" + user["id"] + "/oidc"
    mapping = dict(issuer=issuer, subject="member")
    with patch("asyncio.BaseEventLoop.getaddrinfo", return_value=[(0,0,0,0,("127.0.0.1",443))]):
        await call("/api/oidc/start", method="POST", status=503)
    with patch.object(federation, "transport", httpx.MockTransport(provider)):
        await login(403)
        await call(link, mapping, admin, method="PUT")
        for field in ("iss", "aud", "nonce", "sub", "azp"):
            await login(403, **{field: "other"})
        await login(403, exp=1)
        await login(403, expired=True)
        await call(link, mapping, admin, 409, "PUT")
        member = await login(200)
        assert not (await call("/api/me", auth=member))["is_admin"]
        await call(link, mapping, member, 403, "PUT")
        device = await call("/api/device", dict(audience="cli"))
        await call("/api/device/approve", dict(audience="cli", user_code=device["user_code"]), member)
        patch_body = {"Operations": [{"op": "replace", "path": "active", "value": False}]}
        await call(path, patch_body, token, method="PATCH")
        await call("/api/me", auth=member, status=401)
        await login(403)
        await call(path, dict(data, active=True), token, method="PUT")
        await call("/api/device/token", dict(audience="cli", device_code=device["device_code"]), status=403)
        member = await login(200)
        await call(link, dict(mapping, subject="stale"), admin, 409, "DELETE")
        await call("/api/me", auth=member)
        await call(link, mapping, admin, method="DELETE")
        await call("/api/me", auth=member, status=401)
        await login(403)
        trial = await call("/api/access/provider/test", dict(binding_claim="directory_id"), admin)
        flow = parse_qs(urlsplit(trial["url"]).query)
        claims.update(sub="new-subject", directory_id="123", nonce=flow["nonce"][0])
        trial_result = await call("/api/access/provider/finish",
            dict(state=flow["state"][0], code="trial", proof=trial["proof"]), admin)
        assert trial_result["binding_verified"]
        await managed(call, client, admin, token, user, login)
        await call(path, auth=token, method="DELETE", status=204)
        await call(path, auth=token, status=404)
    await provider_test(call, admin, issuer, jwk, key)
    await client.aclose()


if __name__ == "__main__":
    if "--inside" in sys.argv:
        import asyncio
        asyncio.run(exercise())
    else:
        import signal
        import subprocess
        from runtime_smoke import compose, shutdown, ROOT, PROJECT
        signal.signal(signal.SIGTERM, shutdown)
        print("Testing", PROJECT, flush=True)
        try:
            os.environ.update(SCIM_ENABLED="false", OIDC_ENABLED="false")
            compose("up", "--build", "--wait", "--wait-timeout", "60", "api", timeout=240)
            subprocess.run(["docker", "compose", "-p", PROJECT, "exec", "-T", "api",
                            "python", "-", "--inside"], cwd=ROOT, check=True, timeout=35,
                           input=((ROOT / "tests/scim_contract.py").read_bytes() + b"\ndirectory_exercise=exercise\n"
                                  + (ROOT / "tests/provider_contract.py").read_bytes() + b"\n"
                                  + (ROOT / "tests/access_contract.py").read_bytes() + b"\n"
                                  + (ROOT / "tests/federation_smoke.py").read_bytes()))
        finally:
            compose("down", "--volumes", "--rmi", "local", timeout=60)
        print("Federation smoke test passed")
