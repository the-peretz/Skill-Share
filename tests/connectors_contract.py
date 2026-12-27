"""Executed in a disposable API container. Provider traffic is mocked."""
import asyncio
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from cryptography.fernet import Fernet
from unittest.mock import AsyncMock, patch

import httpx
import connectors
import checks
import gateway
import identity
from app import app, migrate
from database import engine
from identity import query

repo = "demo/skills"
url = "https://hooks.slack.com/services/T/B/example"
config = dict(GITHUB_SYNC_ENABLED="true", GITHUB_SYNC_REPO=repo, GITHUB_SYNC_TOKEN="fake",
              GITHUB_IMPORT_ENABLED="true", SLACK_ENABLED="true", SLACK_WEBHOOK_URL=url)
source = dict(repo="public/demo", path="demo/SKILL.md")
calls = []
pulls = []
slack_ok = False


async def mock(transport, req):
    calls.append(req)
    path = req.url.path
    if req.url.host == "hooks.slack.com":
        assert str(req.url) == url and json.loads(req.content) == {"text": "Released demo 1.0.0"}
        return httpx.Response(200 if slack_ok else 500, text="ok" if slack_ok else "sensitive")
    assert req.url.host == "api.github.com" and req.url.scheme == "https"
    if path.startswith("/repos/public/"):
        assert "authorization" not in req.headers
        if path == "/repos/public/redirect":
            return httpx.Response(302, headers={"Location": "https://other.invalid"})
        if "/contents/" in path:
            assert path.endswith("/contents/demo/SKILL.md")
            return httpx.Response(200, json=dict(type="file", encoding="base64",
                content=base64.b64encode(b"Demo").decode()))
        return httpx.Response(200, json={"private": path != "/repos/public/demo"})
    assert req.headers["authorization"] == "Bearer fake"
    assert path.startswith("/repos/demo/skills")
    if path.endswith("/pulls"):
        if req.method == "GET":
            assert req.url.params["state"] == "all"
            return httpx.Response(200, json=pulls)
        pulls.append({"number": 17})
        return httpx.Response(201, json=pulls[0])
    if path.endswith("/git/trees"):
        assert {item["path"]: item["content"] for item in json.loads(req.content)["tree"]} == {
            "skills/demo/1.0.0/SKILL.md": "Demo", "skills/demo/1.0.0/ref.txt": "Support"}
    if path.endswith("/git/ref/heads/main"):
        return httpx.Response(200, json={"object":{"sha":"abc"}})
    if path.endswith("/git/commits/abc"):
        return httpx.Response(200, json={"tree":{"sha":"def"}})
    if "/commits/main" in path:
        return httpx.Response(200, json={"patch": "x"*600000})
    if "/git/ref/heads/" in path:
        return httpx.Response(404)
    return httpx.Response(200 if req.method == "GET" else 201,
                          json={"default_branch": "main", "sha": "abc"})


async def exercise(api):
    global slack_ok
    for name in ("SLACK_WEBHOOK_URL", "GITHUB_SYNC_TOKEN", "GITHUB_SYNC_REPO"):
        with patch.dict(os.environ, {**config, name: ""}, clear=True):
            try:
                connectors.configure()
            except RuntimeError:
                continue
            raise AssertionError(name)
    async with engine.begin() as conn:
        await conn.run_sync(migrate)
        uid = (await query(conn, """
            INSERT INTO users(name,email,password_hash,is_admin) VALUES ('a','a@a','x',true) RETURNING id
        """)).scalar_one()
        team = (await query(conn, "INSERT INTO teams(name) VALUES ('a') RETURNING id")).scalar_one()
        dept = (await query(conn, "INSERT INTO departments(name) VALUES ('b') RETURNING id")).scalar_one()
        api.headers["authorization"] = "Bearer " + (await identity.new_session(conn, uid))["token"]
    with patch.dict(os.environ, {}, clear=True):
        connectors.configure()
    gateway.active = None
    assert (await api.post("/api/community/github", json=source)).status_code == 503
    for action in ("review", "generate"):
        assert (await api.post("/api/assist", json=dict(action=action, text="test"))).status_code == 503
    assert not calls
    with patch.dict(os.environ, config, clear=True):
        connectors.configure()
    for path in ("../SKILL.md", "//x/SKILL.md", "a%2f/SKILL.md", "bad", "a?b/SKILL.md"):
        assert (await api.post("/api/community/github", json=dict(source, path=path))).status_code == 422
    assert not calls
    for name in ("private", "redirect"):
        before = len(calls)
        result = await api.post("/api/community/github", json=dict(source, repo="public/" + name))
        assert result.is_error and len(calls) == before + 1
    assert (await api.post("/api/community/github", json=source)).json() == {"content": "Demo"}
    gateway.active = gateway.Connection("https://example.invalid", "fixture", "")
    with patch.object(checks, "generate", AsyncMock(return_value="advice")) as generate:
        for action in ("review", "generate"):
            assert (await api.post("/api/assist", json=dict(action=action, text="test"))).json() == {"output": "advice"}
        assert generate.await_count == 2

    for slug, scope in [("team", dict(team_id=str(team))), ("dept", dict(department_id=str(dept))), ("demo", {})]:
        data = dict(slug=slug, version="1.0.0", name="Test", description="test",
                    files={"SKILL.md": "Demo", "ref.txt": "Support"}, cases=[dict(input="test", contains=["yes"])])
        vid = (await api.post("/api/skills", json=dict(data, **scope))).json()["id"]
        review = f"/api/skills/{slug}/versions/{vid}/review"
        assert (await api.post(review, json={"decision": "approved"})).json()["status"] == "pending"
        assert (await api.get("/api/deliveries")).json() == []
        async with engine.begin() as conn:
            await query(conn, """
                UPDATE skill_versions SET scan='passed',evaluation='passed',coverage=manifest,
                case_results='{true}',passed=1 WHERE id=:vid
            """, vid=vid)
        assert (await api.post(review, json={"decision": "approved"})).json()["status"] == "released"
    assert len((await api.get("/api/deliveries")).json()) == 2
    with patch.dict(os.environ, {}, clear=True):
        connectors.configure()
    before = len(calls)
    assert not await connectors.process_one() and len(calls) == before
    with patch.dict(os.environ, config, clear=True):
        connectors.configure()
    for _ in range(4):
        async with engine.begin() as conn:
            await query(conn, "UPDATE release_deliveries SET due=now()")
        assert await connectors.process_one()
    assert not await connectors.process_one()
    rows = {r["channel"]: r for r in (await api.get("/api/deliveries")).json()}
    assert rows["github"]["status"] == "delivered" and len(pulls) == 1
    assert rows["slack"]["status"] == "failed" and rows["slack"]["attempts"] == 3
    assert "sensitive" not in str(rows)
    retry = "/api/deliveries/" + str(rows["slack"]["id"]) + "/retry"
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=false")
        await query(conn, "UPDATE release_deliveries SET status='pending' WHERE channel='github'")
    assert (await api.get("/api/deliveries")).status_code == 403
    assert (await api.post(retry)).status_code == 403
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=true")
    slack_ok = True
    assert (await api.post(retry)).status_code == 200
    assert (await api.post(retry)).status_code == 409
    assert await connectors.process_one() and await connectors.process_one()
    assert all(r["status"] == "delivered" for r in (await api.get("/api/deliveries")).json())
    assert len(pulls) == 1
    # A restored gateway needs its installation's encryption key.
    with TemporaryDirectory() as directory:
        path = Path(directory) / "external.key"
        credential = Fernet.generate_key()
        path.write_bytes(credential)
        with patch.dict(os.environ, {"MODEL_ENCRYPTION_KEY_FILE": str(path)}, clear=True), \
                patch.object(gateway, "complete", AsyncMock(return_value="OK")):
            draft = dict(base_url="https://example.invalid/v1", model="fixture",
                         key_action="replace", key="synthetic-api-key")
            assert (await api.post("/api/gateway", json=draft)).status_code == 200
            gateway.active = None
            async with engine.connect() as conn:
                path.unlink()
                with TestCase().assertRaises(RuntimeError):
                    await gateway.configure(conn)
                assert not path.exists()
                path.write_bytes(Fernet.generate_key())
                with TestCase().assertRaises(RuntimeError):
                    await gateway.configure(conn)
                path.write_bytes(credential)
                await gateway.configure(conn)
                assert gateway.active.key == draft["key"]
            assert (await api.post("/api/gateway/disable")).status_code == 200
            assert path.read_bytes() == credential
    # Revoke the current portal session while a gateway save is testing connectivity.
    async def revoke(*args):
        async with engine.begin() as conn:
            await query(conn, "DELETE FROM sessions")
        return "OK"

    before = gateway.active
    with patch.object(gateway, "complete", revoke), patch.object(gateway, "persist") as persist:
        draft = dict(base_url="https://example.invalid/v1", model="fixture", key_action="remove")
        assert (await api.post("/api/gateway", json=draft)).status_code == 401
        persist.assert_not_called()
    assert gateway.active is before
    print("Connector contract passed")


async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", mock):
            await exercise(api)


asyncio.run(main())
