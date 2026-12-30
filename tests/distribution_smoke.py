"""End-to-end device client, registry and MCP checks on an isolated installation."""
import base64
from datetime import datetime, timedelta
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request
from zipfile import ZipFile

from runtime_smoke import PROJECT, ROOT, HTTP, check_ready, compose, shutdown, sql

fixture = ("-f", "tests/fixture.yaml")


analytics = "/api/access/analytics"


def check_analytics(call, admin):
    call(analytics, status=401)
    call(analytics + "?days=8", admin, status=422)
    empty = call(analytics, admin)
    assert empty["days"] == 30
    assert empty["top_skills"] == empty["pending"] == []
    assert all(empty[key] == 0 for key in ("released_skills", "adopted_skills", "installs",
                                            "releases", "pending_reviews"))
    assert empty["active_users"] == 1  # setup
    for days in (7, 30, 90):
        result = call(f"{analytics}?days={days}", admin)
        end = datetime.fromisoformat(result["as_of"])
        assert end.utcoffset() == timedelta(0) and result["days"] == days
        assert result["daily"] == [
            dict(date=(end.date() - timedelta(days=i)).isoformat(), active_users=int(i == 0), releases=0)
            for i in reversed(range(days))
        ]


def check_history(call, admin):
    sql("""
        SET TIME ZONE 'UTC';
        INSERT INTO audit_events (user_id, action, detail, created_at)
        SELECT u.id, e.action, 'analytics fixture', e.at_time
        FROM users u CROSS JOIN (VALUES
            ('login', current_date - interval '6 days'),
            ('install', current_date - interval '6 days'),
            ('skill.submit', current_date - interval '5 days'),
            ('access.refresh', current_date - interval '4 days'),
            ('skill.release', current_date - interval '6 days'),
            ('skill.release', current_date - interval '6 days 1 second'),
            ('skill.release', now() + interval '1 day')
        ) AS e(action, at_time) WHERE u.email='other@example.org'
    """)
    result = call(analytics + "?days=7", admin)
    assert result["active_users"] == 2 and result["releases"] == 1
    assert [d["active_users"] for d in result["daily"]] == [1, 1, 0, 0, 0, 0, 2]
    assert [d["releases"] for d in result["daily"]] == [1, 0, 0, 0, 0, 0, 0]
    assert call(analytics, admin)["releases"] == 2
    sql("DELETE FROM audit_events WHERE detail='analytics fixture'")


def check_rankings(call, admin):
    sql("""
        INSERT INTO skills (slug, owner_id)
        SELECT 'rank-' || n, id FROM users CROSS JOIN generate_series(6, 1, -1) n
        WHERE email='admin@example.org';
        INSERT INTO skill_versions (id, slug, version, name, description, manifest, cases, status)
        SELECT gen_random_uuid(), slug, '1.0.0', 'Skill ' || (7 - right(slug, 1)::int),
               'Ranking fixture', '{}', '[{}]', 'released'
        FROM skills WHERE slug LIKE 'rank-%';
        INSERT INTO installs (user_id, slug)
        SELECT u.id, s.slug FROM users u CROSS JOIN skills s
        WHERE s.slug LIKE 'rank-%' AND (u.email='admin@example.org'
            OR (u.email='other@example.org' AND s.slug IN ('rank-6', 'rank-4')))
    """)
    report = call(analytics, admin)
    assert report["released_skills"] == report["adopted_skills"] == 6
    assert report["installs"] == 8
    assert [(s["slug"], s["installs"]) for s in report["top_skills"]] == [
        ("rank-4", 2), ("rank-6", 2), ("rank-1", 1), ("rank-2", 1), ("rank-3", 1)
    ]
    check_review_policy(call, admin)
    sql("""
        DELETE FROM skill_versions WHERE slug LIKE 'rank-%';
        DELETE FROM skills WHERE slug LIKE 'rank-%'
    """)


def check_review_policy(call, admin):
    # Add approved updates to the ranking fixtures with different approval evidence.
    sql("""
        INSERT INTO skill_versions (id, slug, version, name, description, manifest, cases,
                                    decision, submitted_by, approved_by)
        SELECT gen_random_uuid(), s.slug, '2.0.0', s.slug, 'Approval fixture', '{}', '[{}]',
               'approved', CASE WHEN s.slug <> 'rank-1' THEN s.owner_id END,
               CASE WHEN s.slug = 'rank-3' THEN s.owner_id
                    WHEN s.slug <> 'rank-2' THEN u.id END
        FROM skills s CROSS JOIN users u
        WHERE s.slug LIKE 'rank-%' AND u.email='other@example.org'
    """)
    report = call(analytics, admin)
    assert report["pending_reviews"] == 0 and report["pending"] == []
    compose("exec", "-T", "-e", "REQUIRE_INDEPENDENT_APPROVAL=true", "api", "python", "-c", """
import asyncio
from analytics import analytics
report = asyncio.run(analytics())
assert report["pending_reviews"] == 3, report
assert [s["slug"] for s in report["pending"]] == ["rank-1", "rank-2", "rank-3"]
""")


def exercise(home):
    origin = "http://" + check_ready()
    compose("exec", "-T", "api", "python", "-c", """
from distribution import public_origin
assert public_origin("https://example.org:9443/") == "https://example.org:9443"
for invalid in ("https://u:p@example.org", "http://example.org", "https://example.org/foo"):
    try:
        public_origin(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid PUBLIC_ORIGIN accepted")
""")

    def call(path, token=None, body=None, status=200, method=None, **headers):
        req = Request(origin + path, json.dumps(body).encode() if body is not None else None,
                      {"Content-Type": "application/json", "Authorization": f"Bearer {token}", **headers},
                      method=method)
        try:
            response = HTTP.open(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == status, (path, response.status, status)
            if status == 202:
                return
            if status == 200 and (path.endswith(".tgz") or response.headers.get_content_type() == "application/zip"):
                return response.read()
            return json.load(response)

    token = compose("exec", "-T", "api", "python", "-m", "identity")
    admin = call("/api/setup", body=dict(name="Admin", email="admin@example.org",
                                         password="sample password", token=token))["token"]
    assert call("/api/installs", admin) == []
    check_analytics(call, admin)
    team = call("/api/teams", admin, {"name": "Design"})["id"]
    department = call("/api/departments", admin, {"name": "Operations"})["id"]
    account = call("/api/me", admin)["id"]
    call("/api/users/" + account, admin, {"department_id": department,"team_ids":[team]}, method="PATCH")
    admin = call("/api/login", body=dict(email="admin@example.org", password="sample password"))["token"]
    login = dict(email="other@example.org", password="sample password")
    call("/api/users", admin, dict(name="Other", department_id=department, **login))
    other = call("/api/login", body=login)["token"]

    def device(user, **permissions):
        code = call("/api/device", body=dict(audience="mcp"))
        call("/api/device/approve", user, dict(user_code=code["user_code"], audience="mcp", **permissions))
        return call("/api/device/token", body=dict(device_code=code["device_code"], audience="mcp"))["token"]

    mcp = device(admin)
    blocked = device(other)
    call(analytics, other, status=403)
    call(analytics, mcp, status=403)
    check_history(call, admin)
    check_rankings(call, admin)
    example = ROOT / "examples/meeting-summary"
    files = {"SKILL.md": (example / "SKILL.md").read_text(), "notes/data": "hello"}

    def submit(version, approve=True):
        body = dict(slug="summary", name="Summary", description="Notes", version=version,
                    team_id=team, department_id=department, files=files, cases=json.loads((example / "cases.json").read_text()))
        result = call("/api/skills", admin, body)
        path = "/api/skills/summary/versions/" + result["id"]
        if approve:
            call(path + "/review", admin, {"decision": "approved"})
            deadline = time.monotonic() + 25
            while call(path, admin)["status"] != "released":
                assert time.monotonic() < deadline
                time.sleep(.3)

    call("/api/skills", admin, dict(slug="con", name="Reserved", description="Notes",
         version="1.0.0", files=files, cases=json.loads((example / "cases.json").read_text())), 422)
    submit("1.0.0")
    reg = "/api/registry/summary"
    call(reg, other, status=404)
    call("/api/installs/summary", other, status=404, method="PUT")
    call(reg, mcp, status=403)
    cmd = [sys.executable, str(ROOT / "cli/skill_share.py")]
    env = {**os.environ, "HOME": str(home), "SKILL_SHARE_ORIGIN": origin}

    def cli(*args, success=True):
        run = subprocess.run([*cmd, *args], env=env, capture_output=True, text=True, timeout=15)
        assert (run.returncode == 0) == success, (args, run.stderr)
        return run.stdout

    with subprocess.Popen([*cmd, "login", "--no-browser"], env=env, text=True,
                          stdout=subprocess.PIPE) as process, selectors.DefaultSelector() as selector:
        try:
            selector.register(process.stdout, selectors.EVENT_READ)
            assert selector.select(5)
            line = process.stdout.readline()
            assert origin + "/#device" in line
            call("/api/device/approve", admin, dict(audience="cli", user_code=line.split()[-1]))
            assert process.wait(timeout=10) == 0
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
    config = home / ".skill-share/session.json"
    assert config.stat().st_mode & 0o777 == 0o600
    bearer = json.loads(config.read_text())["token"]
    call(analytics, bearer, status=403)
    call("/api/skills", bearer, {}, 403)
    call("/mcp", bearer, {}, 403)
    assert json.loads(cli("doctor", "--json"))["ok"]
    assert "admin@example.org" in cli("whoami")
    assert origin in cli("status")
    cli("--origin", "http://localhost:1", "status", success=False)
    assert "summary" in cli("list") and "summary" in cli("search", "Notes")
    assignment = "/api/assignments/summary"
    call(assignment, other, status=403, method="PUT")
    call(assignment, bearer, status=403, method="PUT")
    call(assignment, admin, method="PUT")
    call(assignment, admin, method="PUT")
    assert call("/api/installs", other) == []  # Department membership alone is insufficient.
    assert call("/api/installs", bearer)[0]["install_sources"] == ["department"]
    report = call(analytics, admin)
    assert report["released_skills"] == 1 and report["installs"] == report["adopted_skills"] == 0
    assert report["top_skills"] == []
    assert call("/api/installs", bearer)[0]["update_from"] is None  # No account history yet.
    extra = dict(email="admin2@example.org", password="sample password")
    call("/api/users", admin, dict(extra, name="Admin2", is_admin=True, department_id=department))
    extra_token = call("/api/login", body=extra)["token"]
    assert call("/api/installs", extra_token) == []
    personal = dict(email="subscriber@example.org", password="sample password")
    uid = call("/api/users", admin, dict(personal, name="Subscriber", department_ids=[department],
                                        team_ids=[team]))["id"]
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        session = dest / ".skill-share/session.json"
        session.parent.mkdir(mode=0o700)
        def member_sync():
            user = call("/api/login", body=personal)["token"]
            d = call("/api/device", body={"audience": "cli"})
            call("/api/device/approve", user, dict(audience="cli", user_code=d["user_code"]))
            code = call("/api/device/token", body=dict(audience="cli", device_code=d["device_code"]))
            session.write_text(json.dumps(dict(origin=origin, token=code["token"], user=uid)))
            session.chmod(0o600)
            result = subprocess.run([*cmd, "sync"], env=dict(env, HOME=tmp), check=True,
                                    capture_output=True, text=True, timeout=15)
            return json.loads(result.stdout), code["token"]
        synced, old = member_sync()
        assert synced[0]["slug"] == "summary"
        call("/api/users/" + uid, admin, dict(team_ids=[]), method="PATCH")
        call("/api/installs", old, status=401)
        synced, old = member_sync()
        assert not synced and (dest / ".agents/skills/summary/notes/data").read_text() == "hello"
        call("/api/users/" + uid, admin, dict(active=False), method="PATCH")
        call("/api/installs", old, status=401)
        call("/api/login", body=personal, status=401)
    cli("sync")
    assert (home / ".agents/skills/summary/notes/data").read_text() == "hello"
    cli("install", "summary")
    assert call("/api/installs", bearer)[0]["install_sources"] == ["personal", "department"]
    call(assignment, admin, method="DELETE")
    assert call("/api/installs", bearer)[0]["install_sources"] == ["personal"]
    target = home / ".agents/skills/summary/notes/data"
    assert target.read_text() == "hello"
    assert call("/api/installs", admin)[0]["install_count"] == 1
    assert not call("/api/installs", other)
    assert call("/api/installs", admin)[0]["update_from"] is None
    previous_release = call("/api/skills/summary", admin)["released"]["id"]
    files["notes/data"] = "new"
    submit("1.0.1")
    submit("1.0.2", False)
    report = call(analytics, admin)
    assert report["released_skills"] == report["adopted_skills"] == report["installs"] == 1
    assert report["releases"] == 2 and report["pending_reviews"] == 1
    assert report["top_skills"] == [dict(slug="summary", name="Summary", installs=1)]
    pending, = report["pending"]
    assert datetime.fromisoformat(pending.pop("created_at")).tzinfo
    assert pending == dict(slug="summary", name="Summary", version="1.0.2")
    call("/api/installs/summary", extra_token, method="PUT")
    assert call("/api/installs", extra_token)[0]["update_from"] is None
    download = "/api/skills/summary/download"
    call(download + "?expected_release=" + previous_release, admin, status=409)
    assert call("/api/installs", admin)[0]["update_from"] == "1.0.0"
    assert call("/api/installs", other) == []
    call("/api/installs/summary", extra_token, method="DELETE")
    assert "1.0.2" not in cli("info", "summary") + cli("versions", "summary")
    target.write_text("mine")
    cli("sync", success=False)
    cli("uninstall", "summary", success=False)
    assert target.read_text() == "mine"
    target.write_text("hello")
    link = target.parent / "unexpected"
    link.symlink_to(config)
    cli("sync", success=False)
    assert link.is_symlink()
    link.unlink()
    cli("sync")
    assert target.read_text() == "new"
    assert call("/api/installs", admin)[0]["update_from"] is None
    current_release = call("/api/skills/summary", admin)["released"]["id"]
    for path in (download + "?expected_release=" + current_release, download):
        with ZipFile(BytesIO(call(path, admin))) as archive:
            assert archive.read("notes/data") == b"new"
    cli("uninstall", "summary")
    assert not target.exists() and call("/api/installs", admin) == []
    manifest = call(reg + "/manifest", bearer)
    assert call("/api/skills/summary/manifest", admin) == manifest
    pack = call(reg, bearer)
    assert pack["dist-tags"]["latest"] == "1.0.1"
    dist = pack["versions"]["1.0.1"]["dist"]
    assert dist["tarball"].startswith(origin + reg + "/-/")
    path = dist["tarball"][len(origin):]
    call(path, other, status=404)
    blob = call(path, bearer)
    assert dist["integrity"] == "sha512-" + base64.b64encode(hashlib.sha512(blob).digest()).decode()
    with tarfile.open(fileobj=BytesIO(blob)) as archive:
        for name, content in files.items():
            assert archive.extractfile("package/skill/" + name).read().decode() == content

    # Allow the npm client to fetch only from this disposable registry.
    npmrc = home / ".npmrc"
    npmrc.touch(mode=0o600)
    npmrc.write_text(f"registry={origin}/api/registry/\n{origin[5:]}/api/registry/:_authToken={bearer}\n")
    subprocess.run(["npm", "pack", "summary@latest", "--ignore-scripts", "--fetch-retries=0",
                    "--no-update-notifier", "--cache", str(home / "cache")],
                   cwd=home, env={"PATH": os.environ["PATH"], "HOME": str(home)},
                   timeout=15, check=True)
    assert (home / "summary-1.0.1.tgz").read_bytes() == blob

    npmrc.unlink()
    cli("configure", "--apply")
    assert not npmrc.exists()
    private = home / ".skill-share/npmrc"
    subprocess.run(["npm", "pack", "@skill-share/summary@latest", "--userconfig", str(private), "--ignore-scripts",
                    "--no-update-notifier", "--fetch-retries=0", "--cache", str(home / "scoped-cache")],
                   cwd=home, env={"PATH": os.environ["PATH"], "HOME": str(home),
                                  "SKILL_SHARE_NPM_TOKEN": bearer, "npm_config_registry":"http://127.0.0.1:1/"},
                   timeout=15, check=True, capture_output=True)
    with tarfile.open(home / "skill-share-summary-1.0.1.tgz") as archive:
        assert json.load(archive.extractfile("package/package.json"))["name"] == "@skill-share/summary"
    cli("configure", "--undo")
    assert not private.exists()

    def rpc(method, params=None, token=mcp):
        result = call("/mcp", token, dict(jsonrpc="2.0", method=method, id=1, params=params or {}))
        return result["result"]

    call("/mcp", mcp, {}, 403, Origin="https://example.org")
    assert rpc("initialize", {"protocolVersion": "2025-06-18"})["capabilities"]["tools"] == {}
    call("/mcp", mcp, dict(jsonrpc="2.0", method="notifications/initialized"), 202)
    assert rpc("tools/list")["tools"] and rpc("resources/list")["resources"]
    assert {r["uri"] for r in rpc("resources/list", token=blocked)["resources"]} == {
        "skill-share://identity", "skill-share://catalog"}

    def tool(name, **arguments):
        result = rpc("tools/call", dict(name=name, arguments=arguments))
        return json.loads(result["content"][0]["text"])

    slug = dict(slug="summary")
    for name in ("details", "files", "install"):
        assert rpc("tools/call", dict(name=name, arguments=slug), blocked)["isError"]
    invalid = dict(jsonrpc="2.0", id=17, method="tools/call", params={"name": "install"})
    assert call("/mcp", mcp, invalid)["error"]["code"] == -32602
    assert tool("search", query="notes")[0]["slug"] == "summary"
    assert tool("details", **slug)["latest"]["version"] == "1.0.1"
    assert len(tool("versions", **slug)) == 2
    assert tool("diff", **slug, before="1.0.0", after="1.0.1")["notes/data"] == {
        "old": "hello", "new": "new"}
    assert tool("files", **slug)["manifest"] == manifest
    assert tool("teams") and "team_ids" in tool("memberships")
    assert tool("install", **slug)["ok"] and tool("installs")
    assert tool("uninstall", **slug)["ok"]
    uri = rpc("resources/list")["resources"][0]["uri"]
    assert json.loads(rpc("resources/read", {"uri": uri})["contents"][0]["text"])["files"] == files
    scoped_workflows(call, rpc, device, admin, other, mcp, files)
    cli("logout")
    assert not config.exists()
    call(reg, bearer, status=401)
    call("/api/logout", mcp, {})
    call("/mcp", mcp, {}, 401)


def scoped_workflows(call, rpc, device, admin, other, default, files):
    def names(token):
        return {t["name"] for t in rpc("tools/list", token=token)["tools"]}

    def invoke(token, name, /, **arguments):
        result = rpc("tools/call", dict(name=name, arguments=arguments), token)
        assert not result.get("isError"), result
        return json.loads(result["content"][0]["text"])

    def denied(token, name, /, **arguments):
        assert rpc("tools/call", dict(name=name, arguments=arguments), token)["isError"]

    def read(token, key):
        response = rpc("resources/read", {"uri": "skill-share://" + key}, token)
        return json.loads(response["contents"][0]["text"])

    for audience, user, scopes, status in (("cli", admin, ["author"], 403),
                                            ("mcp", other, ["reviewer"], 403),
                                            ("mcp", admin, ["admin"], 422)):
        code = call("/api/device", body=dict(audience=audience))
        call("/api/device/approve", user, dict(user_code=code["user_code"], audience=audience,
                                               scopes=scopes), status)
    author = device(other, scopes=["author"])
    reviewer = device(admin, scopes=["reviewer"])
    assert read(default, "identity")["scopes"] == []
    assert read(author, "identity")["scopes"] == ["author"]
    assert read(author, "catalog") == []
    assert "submit" in names(author) and "review" not in names(author)
    assert "review" in names(reviewer) and "submit" not in names(reviewer)
    assert not names(default).intersection({"submit", "audit", "review", "inspect"})
    call("/api/audit", reviewer, status=403)
    call("/api/skills", author, {}, 403)
    for token in (default, author):
        denied(token, "audit")
        denied(token, "pending")
        request = dict(jsonrpc="2.0", id=1, method="resources/read", params={"uri": "skill-share://pending"})
        assert call("/mcp", token, request)["error"]["code"] == -32002

    body = dict(slug="draft", name="Draft", description="Example", version="1.0.0", files=files,
                cases=[dict(input="Mira", contains=["missing"])])
    denied(default, "submit", **body)
    denied(reviewer, "submit", **body)
    denied(author, "submit", **dict(body, files={"../SKILL.md": "bad"}))
    for action in ("generate", "review"):
        assert invoke(author, "assist", action=action, text="Mira")["output"].startswith("Mira")
    first = invoke(author, "submit", **body)
    ref = dict(slug="draft", version_id=first["id"])
    assert invoke(author, "inspect", **ref)["files"] == files
    assert invoke(reviewer, "inspect", **ref)["files"] == files
    denied(device(admin, scopes=["author"]), "inspect", **ref)
    assert any(s["slug"] == "draft" for s in read(reviewer, "pending"))
    assert any(s["slug"] == "draft" for s in invoke(reviewer, "pending"))
    deadline = time.monotonic() + 25
    while invoke(author, "status", **ref)["evaluation"] != "failed":
        assert time.monotonic() < deadline
        time.sleep(.3)
    assert invoke(author, "status", **ref)["case_results"] == [False]
    assert invoke(author, "retry", **ref)["evaluation"] == "pending"
    denied(author, "review", decision="approved", **ref)
    assert invoke(reviewer, "review", decision="rejected", **ref)["status"] == "rejected"
    second = invoke(author, "submit", **dict(body, version="1.0.1"))
    assert invoke(reviewer, "review", slug="draft", version_id=second["id"],
                  decision="approved")["decision"] == "approved"
    assert any(e["action"] == "skill.rejected" and e["detail"] == first["id"]
               for e in invoke(reviewer, "audit"))
    assert invoke(author, "authored")[0]["slug"] == "draft"
    denied(author, "skill_audit", slug="draft")
    assert invoke(reviewer, "skill_audit", slug="draft")
    denied(reviewer, "delete_preview", slug="draft")
    eraser = device(admin, scopes=["delete"])
    preview = invoke(eraser, "delete_preview", slug="draft")
    assert invoke(eraser, "delete_skill", slug="draft", version_id=preview["version_id"],
                  confirmation=preview["confirmation"])["queued"] == 2
    call("/api/logout", reviewer, {})
    call("/mcp", reviewer, {}, 401)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    os.environ.update(MODEL_API_KEY="", PUBLIC_ORIGIN="")
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose(*fixture, "up", "--build", "--wait", "--wait-timeout", "60", "model", "api", timeout=300)
        with tempfile.TemporaryDirectory() as directory:
            exercise(Path(directory))
    finally:
        compose(*fixture, "down", "--volumes", "--rmi", "local", timeout=60)
    print("Distribution smoke test passed")
