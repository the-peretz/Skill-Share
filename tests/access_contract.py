"""A signed login cannot override a SCIM group removal."""
async def managed(call, client, admin, token, user, login):
    import asyncio
    from database import engine
    from identity import query
    groups = "/scim/v2/Groups"
    uid = user["id"]
    group = await call(groups, dict(displayName="Ops", members=[{"value": uid}]), token, 201)
    path = groups + "/" + group["id"]
    team = await call("/api/teams", {"name": "Engineering"}, admin)
    endpoint = "/api/access/policy"

    async def policy(mode, rules, **options):
        revision = (await call(endpoint, auth=admin))["revision"]
        change = dict(mode=mode, rules=rules, revision=revision, **options)
        result = await call(endpoint, change, admin)
        assert "changes" in result
        await call(endpoint, dict(change, preview=result["preview"]), admin)
        await call(endpoint, change, admin, 409)
        return next((c for c in result["changes"] if c["id"] == uid), None)

    async def approve(member, audience="cli"):
        device = await call("/api/device", dict(audience=audience))
        await call("/api/device/approve", dict(audience=audience, user_code=device["user_code"]), member)
        return dict(audience=audience, device_code=device["device_code"])

    async def credentials(member):
        cli, mcp = [(await call("/api/device/token", await approve(member, a)))["token"]
                    for a in ("cli", "mcp")]
        return member, cli, mcp, await approve(member)

    async def revoked(member, cli, mcp, pending):
        for credential, route in [(member, "/api/me"), (cli, "/api/me"),
                                  (cli, "/api/registry"), (mcp, "/mcp")]:
            await call(route, auth=credential, method="POST" if route == "/mcp" else "GET", status=401)
        await call("/api/device/token", pending, status=403)

    rules = [dict(team=team["id"], group=group["id"], manager=True)]
    await call(endpoint, dict(mode="combined", rules=rules, binding_claim="untested", confirm_binding=True,
                              revision=(await call(endpoint, auth=admin))["revision"]), admin, 422)
    departments = [(await call("/api/departments", {"name": name}, admin))["id"]
                   for name in ("Accounting", "Support")]
    multi = rules + [dict(group=group["id"], department=d, manager=i == 1)
                     for i, d in enumerate(departments)]
    conflict = await policy("combined", multi)
    assert conflict["reason"] == "Conflicting departments" and not conflict["department_ids"]
    grants = await policy("combined", multi, binding_claim="directory_id", confirm_binding=True,
                          allow_multiple_departments=True)
    assert grants["department_ids"] == sorted(departments)
    assert grants["managed_department_ids"] == [departments[1]]
    await login(403, directory_id="unknown")
    member = await login(200, directory_id="123", sub="new-subject")
    profile = await call("/api/me", auth=member)
    assert profile["id"] == uid and profile["managed_team_ids"] == [team["id"]]
    assert profile["department_ids"] == sorted(departments)
    assert profile["managed_department_ids"] == [departments[1]]
    await call("/api/users/" + uid, dict(department_ids=[]), admin, 409, "PATCH")
    await call("/api/users/" + uid, dict(team_ids=[]), admin, 409, "PATCH")
    await call(endpoint, auth=member, status=403)
    issued = await credentials(member)
    async with engine.connect() as conn:
        assert (await query(conn, """SELECT count(DISTINCT expires)=1 AND max(expires)<=now()+interval '1 hour'
                                    FROM sessions WHERE user_id=:u""", u=uid)).scalar()
    concurrent = await approve(member)
    remove = {"Operations": [{"op": "remove", "path": "members"}]}
    exchange, _ = await asyncio.gather(client.post("/api/device/token", json=concurrent),
                                       call(path, remove, token, method="PATCH"))
    assert exchange.status_code in (200, 403)
    if exchange.status_code == 200:
        await call("/api/me", auth=exchange.json()["token"], status=401)
    await revoked(*issued)
    await login(403, groups=["Ops"], directory_id="123", sub="new-subject")
    add = {"Operations": [{"op": "add", "path": "members", "value": [{"value": uid}]}]}
    await call(path, add, token, method="PATCH")
    member = await login(200, directory_id="123", sub="new-subject")
    await call("/api/users/" + uid, dict(active=False), admin, method="PATCH")
    await call("/scim/v2/Users/" + uid, {"Operations": [{"op": "replace", "path": "active", "value": True}]},
               token, method="PATCH")
    await login(403, directory_id="123", sub="new-subject")
    await call("/api/users/" + uid, dict(active=True), admin, method="PATCH")
    await login(200, directory_id="123", sub="new-subject")
    await policy("scim", rules)
    link = "/api/users/" + uid + "/oidc"
    identity = dict(issuer="https://id.example.org", subject="new-subject")
    await call(link, dict(identity, subject="other-id"), admin, 409, "PUT")
    await login(403, sub="new-subject", directory_id="123")
    await policy("combined", rules)
    await login(403, sub="new-subject")
    await call(link, identity, admin, method="PUT")
    await login(200, sub="new-subject")
    await call(path, auth=token, method="DELETE", status=204)
    await login(403, directory_id="123", sub="new-subject")
    oidc_rules = [dict(team=team["id"], group="developers", department=departments[0]),
                  dict(group="support", department=departments[1], manager=True)]
    await policy("oidc", oidc_rules, create_users=True, allow_multiple_departments=True)
    claims = dict(email="oidc@example.org", sub="managed", email_verified=True)
    await login(403, groups=["developers"], **dict(claims, email_verified=False))
    both = await login(200, groups=["developers", "support"], **claims)
    assert (await call("/api/me", auth=both))["managed_department_ids"] == [departments[1]]
    member = await login(200, groups=["developers"], **claims)
    await call("/api/me", auth=both, status=401)
    remaining = await call("/api/me", auth=member)
    assert remaining["department_ids"] == [departments[0]] and not remaining["managed_department_ids"]
    issued = await credentials(member)
    delayed = await login(200, deferred=True, groups=["developers"], **claims)
    await login(403, **claims)
    await login(403, resume=delayed)
    await revoked(*issued)
    # An older flow can receive a later identity assertion. The signed time wins.
    import time
    later = await login(403, deferred=True, **claims)
    await asyncio.sleep(1.05)
    member = await login(200, groups=["developers"], **claims)
    later[1]["iat"] = int(time.time()) + 1
    await asyncio.sleep(1.05)
    await login(403, resume=later)
    await call("/api/me", auth=member, status=401)
    await policy("manual", [])
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=true WHERE id=:uid", uid=uid)
    revision = (await call(endpoint, auth=admin))["revision"]
    await call(endpoint, dict(mode="combined", revision=revision, rules=[]), admin, 409)
    async with engine.begin() as conn:
        await query(conn, "UPDATE users SET is_admin=false WHERE id=:uid", uid=uid)
