"""Directory contract exercised with the synthetic federation client."""


async def exercise(call, token, admin, user):
    import os
    from unittest.mock import patch
    from uuid import uuid4

    import federation

    base = "/scim/v2"
    groups = base + "/Groups"
    users = base + "/Users"
    status = "/api/access/scim"
    for path in ("ResourceTypes", "Schemas"):
        response = await call(base + "/" + path, auth=token)
        assert {item["name"] for item in response["Resources"]} == {"User", "Group"}
    assert (await call(base + "/ServiceProviderConfig", auth=token))["patch"]["supported"]
    await call(groups, auth=admin, status=401)
    await call(users, auth=token)
    info = await call(status, auth=admin)
    assert info["read_only"] and info["enabled"] and info["last_users_get"]
    await call(status + "/rotate", auth=admin, method="POST", status=409)
    await call(status, auth=admin, method="DELETE", status=409)

    details = dict(userName="directory@example.org", name={"givenName": "Directory", "familyName": "User"},
                   externalId="directory-id", emails=[{"value": "directory@example.org", "primary": True}])
    other = await call(users, dict(details, active=False), token, 201)
    assert other["name"] == details["name"] and other["emails"] == details["emails"]
    path = users + "/" + other["id"]
    assert not (await call(path, details, token, method="PUT"))["active"]
    assert not (await call(path, {"Operations": [{"op": "replace", "path": "name.givenName",
                                                  "value": "Renamed"}]}, token, method="PATCH"))["active"]

    member = {"value": user["id"]}
    second = {"value": other["id"]}
    data = dict(displayName="Engineering", externalId="directory-group", members=[member])
    group = await call(groups, data, token, 201)
    group_path = groups + "/" + group["id"]
    assert (await call(group_path, auth=token))["members"] == [member]
    for field in ("displayName", "externalId"):
        page = await call(groups + f'?filter={field} eq "{data[field]}"&count=1', auth=token)
        assert page["Resources"] == [group] and page["startIndex"] == 1
    assert not (await call(groups + "?startIndex=2", auth=token))["Resources"]
    error = await call(groups + '?filter=displayName co "Eng"', auth=token, status=400)
    assert error["status"] == "400"

    async def change(*ops, expected=200):
        return await call(group_path, {"Operations": list(ops)}, token, expected, "PATCH")

    add = {"op": "Add", "path": "members", "value": [second]}
    remove = {"op": "Remove", "path": f'members[value eq "{other["id"]}"]'}
    for _ in range(2):
        assert len((await change(add))["members"]) == 2
    for _ in range(2):
        assert (await change(remove))["members"] == [member]
    local = (await call("/api/me", auth=admin))["id"]
    for invalid in (local, group["id"], str(uuid4())):
        await change(add, dict(add, value=[{"value": invalid}]), expected=400)
        assert await call(group_path, auth=token) == group
    renamed = await change({"op": "replace", "value": {"displayName": "New", "members": [second]}})
    assert renamed["id"] == group["id"] and renamed["members"] == [second]
    assert not (await change({"op": "remove", "path": "members"}))["members"]
    await call(group_path, dict(data, members=[second]), token, method="PUT")
    await call(path, auth=token, method="DELETE", status=204)
    assert not (await call(group_path, auth=token))["members"]
    await call(users, dict(details, userName="replacement@example.org"), token, 409)
    await call(group_path, auth=token, method="DELETE", status=204)
    await call(group_path, auth=token, status=404)
    replacement = await call(groups, data, token, 201)
    assert replacement["id"] != group["id"]
    await call(groups + "/" + replacement["id"], auth=token, method="DELETE", status=204)
    info = await call(status, auth=admin)
    assert info["last_group_sync"] and info["last_change"] and info["last_error"]
    assert token not in str(info) and "directory@example.org" not in str(info)

    with patch.dict(os.environ, SCIM_ENABLED="false", SCIM_TOKEN=""):
        federation.configure()
        first = (await call(status + "/generate", auth=admin, method="POST"))["token"]
        await call(users, auth=first)
        rotated = (await call(status + "/rotate", auth=admin, method="POST"))["token"]
        await call(users, auth=first, status=401)
        assert rotated not in str(await call(status, auth=admin))
        await call(groups, auth=rotated)
        await call(status, auth=admin, method="DELETE", status=204)
        await call(groups, auth=rotated, status=404)
    federation.configure()
