"""Exercise local identity with a fresh Compose installation."""

from concurrent.futures import ThreadPoolExecutor
import json
import signal
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

from runtime_smoke import HTTP, PROJECT, check_ready, compose, shutdown, sql


def exercise(origin):
    def call(path, body=None, bearer=None, status=200, method=None):
        request = Request(f"http://{origin}/api/{path}", method=method)
        if body is not None:
            request.data = json.dumps(body).encode()
            request.add_header("Content-Type", "application/json")
        if bearer:
            request.add_header("Authorization", f"Bearer {bearer}")
        try:
            response = HTTP.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            if status is None:
                return response.status
            assert response.status == status, (path, response.status, status)
            return json.load(response)

    assert call("setup") == {"required": True}
    call("me", status=401)
    issue = ("exec", "-T", "api", "python", "-m", "identity")
    credentials = dict(email="owner@example.org", password="sample password")
    setup = dict(credentials, token=compose(*issue), name="Owner")
    sql("UPDATE installation SET setup_expires = now()")
    call("setup", setup, status=403)
    setup["token"] = compose(*issue)
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: call("setup", setup, status=None), range(2)))
    assert sorted(statuses) == [200, 409], statuses
    call("setup", setup, status=409)
    assert call("setup") == {"required": False}
    assert sql("SELECT password_hash FROM users").startswith("$argon2id$")
    admin = call("login", credentials)["token"]
    owner = call("me", bearer=admin)
    assert owner["is_admin"] and "password_hash" not in owner
    call(f"users/{owner['id']}", {"active": False}, admin, 409, "PATCH")
    team = call("teams", {"name": "Blue"}, admin)
    department = call("departments", {"name": "Operations"}, admin)
    account = dict(credentials, email="member@example.org")
    user = call("users", dict(account, name="Member", team_ids=[team["id"]],
                              department_id=department["id"]), admin)
    call("users", dict(account, name="Duplicate"), admin, 409)
    member = call("login", account)["token"]
    assert call("me", bearer=member) == user
    assert user["team_ids"] == [team["id"]] and user["department_id"] == department["id"]
    first = department["id"]
    second = call("departments", {"name": "Sales"}, admin)["id"]
    assert user["department_ids"] == [first] and user["managed_department_ids"] == []
    path = f"users/{user['id']}"
    call(path, {"managed_department_ids": [second]}, admin, 422, "PATCH")
    call(path, {"department_id": first, "department_ids": [second]}, admin, 422, "PATCH")
    changed = call(path, {"department_ids": [first, second],
                          "managed_department_ids": [second]}, admin, method="PATCH")
    assert set(changed["department_ids"]) == {first, second}
    assert changed["managed_department_ids"] == [second]
    assert changed["department_id"] is None and changed["managed_department_id"] is None
    call("me", bearer=member, status=401)
    member = call("login", account)["token"]
    call(path, {"department_ids": [first]}, admin, method="PATCH")
    call("me", bearer=member, status=401)
    member = call("login", account)["token"]
    assert call("me", bearer=member) == user
    call("users", bearer=member, status=403)
    call("audit", bearer=member, status=403)
    call("teams", {"name": "Test"}, member, 403)
    assert team in call("teams", bearer=member)
    assert department in call("departments", bearer=member)
    pending = call("device", {"audience": "cli"})
    race = Path(__file__).with_name("approval_race.py").read_text()
    subprocess.run(["docker", "compose", "-p", PROJECT, "exec", "-T", "api", "python", "-c", race],
                   cwd=Path(__file__).resolve().parents[1], timeout=15, check=True, text=True,
                   input=json.dumps([admin, member, pending["user_code"]]))
    credentials["password"] = "new owner password"
    admin = call("login", credentials)["token"]
    account["password"] = "changed password"
    member = call("login", account)["token"]
    call(f"users/{user['id']}", {"active": False}, admin, method="PATCH")
    call(f"users/{user['id']}", {"active": True}, admin, method="PATCH")
    call("me", bearer=member, status=401)
    assert len(call("users", bearer=admin)) == 2
    multiple = call("users", dict(account, name="Lead", email="lead@example.org",
                                  department_ids=[first, second], managed_department_ids=[first, second]), admin)
    assert multiple["department_ids"] == multiple["managed_department_ids"] == sorted([first, second])
    single = call(f"users/{multiple['id']}", {"department_id": second}, admin, method="PATCH")
    assert single["department_ids"] == single["managed_department_ids"] == [second]
    assert single["department_id"] == single["managed_department_id"] == second
    assert len(call("audit", bearer=admin)) >= 5
    for audience in ("cli", "mcp"):
        device = call("device", {"audience": audience})
        exchange = dict(audience=audience, device_code=device["device_code"])
        call("device/token", exchange, status=428)
        approval = dict(audience=audience, user_code=device["user_code"])
        call("device/approve", approval, admin)
        call("device/approve", approval, admin, 403)
        token = call("device/token", exchange)["token"]
        call("device/token", exchange, status=403)
        call("me", bearer=token, status=200 if audience == "cli" else 403)
        call("users", bearer=token, status=403)
        call("logout", {}, token)
        call("me", bearer=token, status=401)
    call("logout", {}, admin)
    call("me", bearer=admin, status=401)
    for status in [401] * 5 + [429]:
        call("login", dict(account, password="wrong"), status=status)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "60", timeout=300)
        exercise(check_ready())
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Identity smoke test passed")
