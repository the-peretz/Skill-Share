"""Run directly for isolated end-to-end OAuth checks, or pass --unit for parser checks."""
import base64
import hashlib
import json
from pathlib import Path
import signal
import sys
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request

from runtime_smoke import HTTP, check_ready, compose, shutdown, sql

origin = "https://skills.example.org"
resource = origin + "/mcp"
redirect = "http://127.0.0.1:8123/callback"
verifier = "a" * 60
challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
params = dict(client_id="desktop", resource=resource, redirect_uri=redirect, response_type="code",
              code_challenge=challenge, code_challenge_method="S256", state="x&code=z", scope="mcp author")
invalid = [dict(client_id="bad"), dict(resource=resource + "/"), dict(redirect_uri=redirect + "/"),
           dict(code_challenge_method="plain"), dict(code_challenge=""), dict(scope="mcp admin")]


def unit():
    import os
    os.environ.update(PUBLIC_ORIGIN=origin, MCP_OAUTH_CLIENT_ID="desktop", MCP_OAUTH_REDIRECT_URI=redirect)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    import mcp_oauth as oauth
    from fastapi import HTTPException
    oauth.configure()
    assert oauth.authorization(urlencode(params)) == params
    for value in [urlencode(params | change) for change in invalid] + [urlencode(params) + "&scope=mcp"]:
        try:
            oauth.authorization(value)
        except HTTPException:
            continue
        raise AssertionError("Invalid authorization accepted")
    for uri in ["https://u@host/", "http://example.com/", "https://host/#x", "https://host/?code=x"]:
        os.environ["MCP_OAUTH_REDIRECT_URI"] = uri
        try:
            oauth.configure()
        except ValueError:
            continue
        raise AssertionError("Invalid redirect accepted")


def exercise():
    host = "http://" + check_ready()

    def call(path, body=None, token=None, status=200, method=None):
        form = path == "/api/oauth/token"
        data = (urlencode(body) if form else json.dumps(body)).encode() if body is not None else None
        req = Request(host + path, data, {"Content-Type": "application/x-www-form-urlencoded" if form
                                         else "application/json"}, method=method)
        if path.startswith("/scim/"):
            req.add_header("Content-Type", "application/scim+json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            res = HTTP.open(req, timeout=5)
        except HTTPError as error:
            res = error
        with res:
            assert res.status == status, (path, res.status, status)
            if path == "/mcp" and status == 401:
                assert 'scope="mcp"' in res.headers["WWW-Authenticate"]
                assert origin + "/.well-known/oauth-protected-resource/mcp" in res.headers["WWW-Authenticate"]
            if form:
                assert res.headers["Cache-Control"] == "no-store"
            return json.load(res)

    call("/mcp", {}, status=401)
    assert call("/.well-known/oauth-protected-resource/mcp")["scopes_supported"] == ["mcp"]
    assert call("/.well-known/oauth-protected-resource/mcp")["resource"] == resource
    assert call("/.well-known/oauth-authorization-server")["code_challenge_methods_supported"] == ["S256"]
    setup = compose("exec", "-T", "api", "python", "-m", "identity")
    admin = call("/api/setup", dict(name="Admin", email="admin@example.org",
                                    password="sample password", token=setup))["token"]
    login = dict(email="member@example.org", password="sample password")
    provisioner = "disposable-test-0123456789abcdefghijklmnopqrstuvwxyz"
    profile = dict(userName=login["email"], displayName="Member")
    uid = call("/scim/v2/Users", profile, provisioner, 201)["id"]
    sql("UPDATE users SET managed_by='scim' WHERE email='member@example.org'")
    call("/api/users/" + uid, dict(password=login["password"]), admin, method="PATCH")
    member = call("/api/login", login)["token"]
    sql("UPDATE sessions SET expires=now()+interval '5 minutes' WHERE user_id="
        "(SELECT id FROM users WHERE email='member@example.org')")
    assert call("/api/oauth/request?" + urlencode(params))["scopes"] == ["mcp", "author"]

    def consent(allow=True, status=200, **change):
        response = call("/api/oauth/consent", dict(query=urlencode(params | change), allow=allow), member, status)
        if status == 200:
            uri = urlsplit(response["redirect_uri"])
            assert uri._replace(query="").geturl() == redirect
            result = parse_qs(uri.query)
            assert result["state"] == [params["state"]]
            return result

    for change in invalid:
        consent(status=400, **change)
    consent(status=403, scope="mcp reviewer")
    assert consent(False)["error"] == ["access_denied"]

    def exchange(code, status=400, **change):
        body = dict(client_id="desktop", code=code, resource=resource, grant_type="authorization_code",
                    code_verifier=verifier, redirect_uri=redirect)
        return call("/api/oauth/token", body | change, status=status)

    code = consent()["code"][0]
    for change in invalid[:3] + [dict(code_verifier="b" * 60)]:
        exchange(code, **change)
    result = exchange(code, 200)
    assert result["scope"] == "mcp author" and 0 < result["expires_in"] <= 300
    token = result["access_token"]
    exchange(code)
    call("/api/me", token=token, status=403)
    call("/mcp", dict(jsonrpc="2.0", method="ping", id=1), token)
    code = consent()["code"][0]
    sql("UPDATE oauth_codes SET expires=now()")
    exchange(code)
    code = consent()["code"][0]
    call("/scim/v2/Users/" + uid, dict(profile, active=False), provisioner, method="PUT")
    call("/scim/v2/Users/" + uid, dict(profile, active=True), provisioner, method="PUT")
    exchange(code)
    call("/mcp", {}, token, 401)


if __name__ == "__main__":
    if "--unit" in sys.argv:
        unit()
    else:
        signal.signal(signal.SIGTERM, shutdown)
        try:
            compose("-f", "tests/oauth.yaml", "up", "--build", "--wait", "--wait-timeout", "60", timeout=300)
            exercise()
        finally:
            compose("down", "-v", "--remove-orphans", timeout=60)
