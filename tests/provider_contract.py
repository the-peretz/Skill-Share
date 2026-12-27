"""Exercise a separately tested provider without any network access."""
async def provider_test(call, admin, issuer, jwk, key):
    from unittest.mock import patch
    import os
    import secrets
    from fastapi import HTTPException
    from urllib.parse import urlsplit, parse_qs
    import time
    import jwt
    import httpx
    import federation
    root = "/api/access/provider"
    assert (await call(root, auth=admin))["read_only"]
    await call(root, auth=admin, method="DELETE", status=409)
    with patch.dict(os.environ, OIDC_ENABLED="false"):
        federation.configure()
        config = dict(issuer=issuer, client_id="test", client_secret="only-for-this-test",
                      authorization_url=issuer + "/authorize", token_url=issuer + "/token",
                      jwks_url=issuer + "/keys", scopes="openid email", response_mode="query",
                      auth_method="client_secret_basic")
        await call(root+"/test", dict(config, token_url="http://localhost"), admin, 422)
        from provider import destination
        for address in ["127.0.0.1", "169.254.169.254", "::1"]:
            with patch("asyncio.BaseEventLoop.getaddrinfo", return_value=[(0,0,0,0,(address,443))]):
                try:
                    await destination(httpx.URL(issuer))
                except ValueError:
                    continue
                raise AssertionError("Private provider address accepted")
        redirect = False
        groups = ["east"]
        def mock(request):
            if redirect:
                return httpx.Response(302, headers={"Location":"https://invalid.example.org"})
            if "well-known" in request.url.path:
                return httpx.Response(200, json=dict(issuer=issuer, authorization_endpoint=config["authorization_url"],
                    token_endpoint=config["token_url"], jwks_uri=config["jwks_url"]))
            if request.url.path == "/keys":
                return httpx.Response(200, json={"keys":[dict(jwk, kid="1")]})
            assert request.headers["Authorization"].startswith("Basic ")
            now = int(time.time())
            claims = dict(iss=issuer, sub="tester", aud="test", iat=now, exp=now+60, nonce=params["nonce"][0], groups=groups)
            return httpx.Response(200, json={"id_token":jwt.encode(claims, key, algorithm="RS256", headers={"kid":"1"})})
        with patch.object(federation,"transport",httpx.MockTransport(mock)):
            start = await call(root+"/test", config, admin)
            params = parse_qs(urlsplit(start["url"]).query)
            assert params["response_mode"] == ["query"]
            body = dict(state=params["state"][0], proof=start["proof"], code="test-code")
            report = await call(root+"/finish", body, admin)
            assert "token" not in report and not (await call("/api/oidc"))["issuer"]
            await call(root+"/finish", body, admin,403)
            await call(root+"/activate", {"ticket":report["ticket"]}, admin)
            assert (await call("/api/oidc"))["issuer"] == issuer
            assert config["client_secret"] not in str(await call(root, auth=admin))
            await call(root+"/activate", {"ticket":report["ticket"]}, admin, 409)

            async def begin_test():
                nonlocal params
                start = await call(root+"/test", dict(config, client_secret="", scopes="openid"), admin)
                params = parse_qs(urlsplit(start["url"]).query)
                return dict(state=params["state"][0], proof=start["proof"], code="test-code")

            stale = await begin_test()
            departments = [await call("/api/departments", {"name": name}, admin) for name in ("East", "West")]
            path = "/api/access/policy"
            policy = dict(mode="oidc", revision=(await call(path, auth=admin))["revision"],
                          rules=[dict(group=d["name"].lower(), department=d["id"]) for d in departments])
            preview = await call(path, policy, admin)
            await call(path, dict(policy, preview=preview["preview"]), admin)
            await call(root+"/finish", stale, admin, 403)
            report = await call(root+"/finish", await begin_test(), admin)
            assert report["matched"] == ["east"] and report["grants"][0]["department"] == departments[0]["id"]
            groups.append("west")
            report = await call(root+"/finish", await begin_test(), admin)
            assert "Conflicting departments" in report["issues"] and not report["grants"]
            user = await call("/api/users", dict(name="Test", email="provider@example.org",
                                                 password=secrets.token_urlsafe()), admin)
            await call("/api/users/"+user["id"]+"/oidc", dict(issuer=issuer, subject="tester"), admin, method="PUT")
            await call(root+"/activate", {"ticket":report["ticket"]}, admin, 409)

            async def login_flow():
                nonlocal params
                start = await call("/api/oidc/start", method="POST")
                params = parse_qs(urlsplit(start["url"]).query)
                return dict(state=params["state"][0], proof=start["proof"], code="test-code")

            member = (await call("/api/oidc/finish", await login_flow()))["token"]
            stale = await login_flow()
            report = await call(root+"/finish", await begin_test(), admin)
            assert report["prospective"] and "Local grants retained" in report["issues"]
            activation = {"ticket":report["ticket"]}
            with patch("provider.audit", side_effect=HTTPException(503, "Injected failure")):
                await call(root+"/activate", activation, admin, 503)
            assert (await call(root, auth=admin))["config"]["scopes"] == "openid email"
            await call("/api/me", auth=member)
            await call(root+"/activate", activation, admin)
            await call("/api/me", auth=member, status=401)
            await call("/api/oidc/finish", stale, status=403)
            assert (await call(root, auth=admin))["config"]["scopes"] == "openid"
            redirect = True
            await call(root+"/test",config,admin,422)
            await call(root+"/test",dict(config,client_secret="",token_url=issuer+"/new"),admin,422)
            assert (await call("/api/oidc"))["issuer"] == issuer
            await call(root, auth=admin, method="DELETE",status=204)
    federation.configure()
