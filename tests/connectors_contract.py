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


async def authoring_contract(api):
    endpoint = "/api/authoring"
    body = dict(files={"SKILL.md": "Demo", "ref.txt": "Existing"})
    case = {"input": "Hello", "contains": ["Hi"]}
    item = {"path": "refs/example.md", "purpose": "Show an example"}
    with patch.object(checks, "generate", AsyncMock(side_effect=RuntimeError("private"))):
        failure = await api.post(endpoint, json=dict(body, action="cases"))
        assert failure.status_code == 503 and "private" not in failure.text
    with patch.object(checks, "generate", AsyncMock(side_effect=gateway.AnswerTooLong())):
        failure = await api.post(endpoint, json=dict(body, action="cases"))
        assert (failure.status_code, failure.json()["detail"]) == (502, "The answer was longer than the limit")
    with patch.object(checks, "generate", AsyncMock()) as generate:
        for action, data in [("cases", {"cases": [case]}), ("plan", {"plan": [item]})]:
            generate.return_value = json.dumps(data)
            assert (await api.post(endpoint, json=dict(body, action=action))).json() == data
            assert generate.await_args.args[2] == 8000
        for action, data in [
            ("cases", {"cases": [case] * 9}), ("cases", {"cases": [dict(case, contains=[])]}),
            ("cases", {"cases": [dict(case, input="a" * 4097)]}),
            ("plan", {"plan": [item, item]}), ("plan", {"plan": [dict(item, path="../bad")]}),
            ("plan", {"plan": [dict(item, path="REF.txt")]}),
        ]:
            generate.return_value = json.dumps(data)
            assert (await api.post(endpoint, json=dict(body, action=action))).status_code == 502
        for raw in ("not-json", '{"cases":[],"cases":[]}', json.dumps({"content": "x" * 32769})):
            generate.return_value = raw
            failure = await api.post(endpoint, json=dict(body, action="resource", item=item))
            assert failure.status_code == 502 and raw not in failure.text
        generate.return_value = json.dumps({"content": "demo"})
        result = await api.post(endpoint, json=dict(body, action="resource", item=item))
        assert result.json() == {"path": item["path"], "content": "demo"}
        generate.reset_mock()
        result = await api.post(endpoint, json=dict(body, action="resource", item=dict(item, path="ref.txt")))
        assert result.status_code == 422 and not generate.called


async def community_checks(api, source):
    from unittest.mock import patch, AsyncMock
    root = "/api/community/sources"
    assert (await api.post(root, json=source)).status_code == 200
    entry, = (await api.get(root)).json()
    path = root + "/" + entry["id"]
    assert entry["state"] == "pending"
    assert (await api.post(path+"/approve")).status_code == 403
    async with engine.begin() as conn:
        other = (await query(conn, """INSERT INTO users(name,email,password_hash,is_admin)
            VALUES ('review','review@a','x',true) RETURNING id""")).scalar_one()
        reviewer = {"authorization": "Bearer "+(await identity.new_session(conn, other))["token"]}
    with patch("community.preview", AsyncMock(return_value={"content":"changed"})):
        assert (await api.post(path+"/approve", headers=reviewer)).status_code == 409
    assert (await api.post(path+"/approve", headers=reviewer)).status_code == 200
    assert (await api.get(path)).json()["content"] == "Demo"
    data = dict(slug="community-demo", version="1.0.0", name="Demo", description="test",
                source_id=entry["id"], files={"SKILL.md":"Demo"}, cases=[dict(input="A",contains=["B"])])
    changed = dict(data, files={"SKILL.md":"changed"})
    assert (await api.post("/api/skills", json=changed)).status_code == 409
    vid = (await api.post("/api/skills", json=data)).json()["id"]
    version = await api.get("/api/skills/community-demo/versions/"+vid)
    assert version.json()["source"] == dict(source, digest=entry["digest"])
    assert (await api.post(path+"/withdraw")).status_code == 200
    assert (await api.post("/api/skills", json=dict(data, version="1.0.1"))).status_code == 409
    assert (await api.get(path)).status_code == 404


async def delivery_contract(api, dept, vid):
    route = f"/api/notifications/{dept}"
    hook = url + "department"
    target = dict(repo="demo/plugins", prefix="plugins/notes/skills", version_id=vid)
    github = "/api/plugins/demo"
    with patch.dict(os.environ, dict(config, GITHUB_SYNC_ALLOWLIST="demo/plugins", DEPARTMENT_SLACK_ENABLED="true")):
        connectors.configure()
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=false")
    assert (await api.post(route, json={"url":hook})).status_code == 403
    assert (await api.post(github, json=target)).status_code == 403
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=true")
    assert (await api.post(route, json={"url":"https://example.invalid"})).status_code == 422
    assert (await api.post(route, json={"url":hook})).status_code == 200
    assert hook not in (await api.get("/api/notifications")).text
    async with engine.begin() as conn:
        assert hook.encode() not in (await query(conn, "SELECT ciphertext FROM department_hooks")).scalar_one()
        for slug in ("dept", "team"):
            current = (await query(conn, "SELECT id FROM skill_versions WHERE slug=:slug", slug=slug)).scalar_one()
            await connectors.enqueue(conn, current)
    with patch.object(connectors, "request", AsyncMock(side_effect=ValueError(hook))):
        error = await api.post(route+"/test")
        assert error.status_code == 502 and hook not in error.text
        assert await connectors.process_one()
    with patch.object(connectors, "request", AsyncMock()) as post:
        async with engine.begin() as conn:
            await query(conn, "UPDATE release_deliveries SET due=now()")
        assert await connectors.process_one()
        assert post.await_count == 1 and post.await_args.args[1:] == (hook, {"text":"Released dept 1.0.0"})
        assert not await connectors.process_one()
        assert (await api.delete(route)).status_code == 200
        assert (await api.post(route+"/test")).status_code == 409
    for invalid in (dict(repo="other/plugins"), dict(prefix="../escape"), dict(prefix=".github/workflows")):
        assert (await api.post(github+"/preview", json={**target, **invalid})).status_code == 422
    assert (await api.post("/api/plugins/dept/preview", json=target)).status_code == 409
    preview = (await api.post(github+"/preview", json=target)).json()
    assert preview["path"] == "plugins/notes/skills/demo/1.0.0"
    assert (await api.post(github, json=target)).status_code == 200
    for _ in range(2):
        assert (await api.post(github+"/republish", json=target)).status_code == 200
    with patch.object(connectors, "publish", AsyncMock()) as publish:
        assert await connectors.process_one()
        assert publish.await_count == 1 and publish.await_args.args[1] == target["repo"]
        assert not await connectors.process_one()
        async with engine.begin() as conn:
            await query(conn, "UPDATE release_deliveries SET status='pending',due=now() WHERE channel='github'")
            await query(conn, "UPDATE skills SET department_id=:dept WHERE slug='demo'", dept=dept)
        await connectors.process_one()
        assert publish.await_count == 1
    with patch.dict(os.environ, config, clear=True):
        connectors.configure()
    assert (await api.post(route, json={"url":hook})).status_code == 503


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
    assert (await api.post("/api/authoring", json={"action": "cases", "files": {"SKILL.md": "a"}})).status_code == 503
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
    await community_checks(api, source)
    gateway.active = gateway.Connection("https://example.invalid", "fixture", "")
    with patch.object(checks, "generate", AsyncMock(return_value="advice")) as generate:
        for action in ("review", "generate"):
            assert (await api.post("/api/assist", json=dict(action=action, text="test"))).json() == {"output": "advice"}
        assert generate.await_count == 2
        assert generate.await_args.args[2] == 8000
        generate.side_effect = gateway.AnswerTooLong()
        failure = await api.post("/api/assist", json=dict(action="generate", text="test"))
        assert (failure.status_code, failure.json()["detail"]) == (502, "The answer was longer than the limit")

    await authoring_contract(api)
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
    for action in ("delivery.success", "delivery.failure", "delivery.retry"):
        query_string = dict(skill="demo", action=action)
        events = (await api.get("/api/access/activity", params=query_string)).json()["items"]
        assert events and {e["version"] for e in events} == {"1.0.0"}, (action, events)
    # A restored gateway needs its installation's encryption key.
    with TemporaryDirectory() as directory:
        path = Path(directory) / "external.key"
        credential = Fernet.generate_key()
        path.write_bytes(credential)
        with patch.dict(os.environ, {"MODEL_ENCRYPTION_KEY_FILE": str(path)}, clear=True), \
                patch.object(gateway, "complete", AsyncMock(return_value="OK")):
            await delivery_contract(api, dept, vid)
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
