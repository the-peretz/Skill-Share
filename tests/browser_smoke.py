"""Run a complete user journey in a temporary stack with Playwright Chromium."""
import os
import signal
import time
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from runtime_smoke import PROJECT, ROOT, compose, shutdown

FIXTURE = ("-f", "tests/fixture.yaml", "-f", "tests/gateway.yaml")


def journey(page, secret):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def layout():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

    page.goto("/")
    for key, value in dict(token=secret, name="Casey", email="casey@example.org",
                           password="temporary sample password").items():
        page.locator(f'input[name="{key}"]').fill(value)
    button("Create administrator").click()
    page.get_by_text("Share the first skill", exact=True).wait_for()
    # Exercise the real popup and callback with same-origin synthetic redirects.
    origin = page.url.split("/#", 1)[0].rstrip("/")
    def simulated(route):
        path = route.request.url.split("/api/access/provider", 1)[1]
        if path == "/test":
            result = dict(url=origin+"/oidc/callback?state=demo&code=mock", proof="fixture")
        elif path == "/finish":
            assert route.request.post_data_json == dict(state="demo", code="mock", proof="fixture")
            result = dict(ticket="sample", claims={"subject": True}, issues=[], matched=[],
                          grants=[], mode="manual", binding_verified=False, prospective=True)
        else:
            result = dict(enabled=False, read_only=False, config=None, callback=origin+"/oidc/callback")
        route.fulfill(json=result)
    page.route("**/api/access/provider**", simulated)
    page.locator('nav a[href="#access"]').click()
    page.get_by_label("Issuer", exact=True).wait_for()
    for field in ("issuer", "token_url", "jwks_url", "authorization_url"):
        page.locator(f'input[name="{field}"]').fill("https://id.example.org/" + field)
    page.locator('input[name="client_id"]').fill("example")
    page.locator('input[name="client_secret"]').fill("synthetic-secret")
    button("Test connection").click()
    button("Activate provider").wait_for()
    page.unroute("**/api/access/provider**", simulated)
    button("Provisioning").click()
    button("Generate token").click()
    secret_field = page.get_by_label("SCIM token", exact=True)
    bearer = secret_field.input_value()
    assert len(bearer) > 40
    check = page.request.get("/scim/v2/Users", headers={"Authorization": "Bearer " + bearer})
    assert check.ok and check.json()["totalResults"] == 0
    page.set_viewport_size({"width": 390, "height": 844})
    layout()
    button("Mappings").click()
    assert bearer not in page.content()
    button("Preview changes").click()
    button("Apply changes").wait_for()
    layout()
    button("Access").click()
    page.get_by_label("Skill slug", exact=True).fill("sample")
    button("Check access").click()
    page.get_by_text("No matching access records", exact=True).wait_for()
    button("Activity").click()
    page.get_by_text("scim.generate", exact=True).wait_for()
    layout()
    page.set_viewport_size({"width": 1360, "height": 880})
    page.locator('nav a[href="#gateway"]').click()

    def connect(key):
        page.get_by_label("Base URL").fill("http://model:8080/v1")
        page.get_by_label("Model ID").fill("keyed" if key else "fixture")
        page.get_by_label("API key (optional)").fill(key)
        assert button("Save gateway").is_disabled()
        button("Test connection").click()
        button("Save gateway").click()
        page.get_by_text("Enabled", exact=True).wait_for()

    connect("fixture-keyed")
    page.get_by_text("API key saved").wait_for()
    assert "fixture-keyed" not in page.content()
    page.set_viewport_size({"width": 390, "height": 844})
    layout()
    button("Disable gateway").click()
    button("Disable and delete").click()
    page.get_by_text("Disabled", exact=True).wait_for()
    connect("")
    page.set_viewport_size({"width": 1360, "height": 880})
    page.locator('nav a[href="#submit"]').click()
    page.locator('[name="name"]').fill("Meeting summary")
    page.locator('[name="slug"]').fill("meeting-summary")
    page.locator('[name="description"]').fill("Capture next steps and owners.")
    page.get_by_label("Changelog").fill("Initial release")
    sample = (ROOT / "examples/meeting-summary/SKILL.md").read_text()
    page.get_by_label("SKILL.md content").fill(sample)
    page.get_by_label("Input", exact=True).fill("Mira will prepare the agenda by Thursday.")
    page.get_by_placeholder("One per line").fill("Mira\nThursday")
    button("Submit for review").click()
    page.get_by_text("You submitted this version.", exact=False).wait_for()
    assert not button("Approve").count()
    # Return to the local default for the single-user onboarding journey.
    compose(*FIXTURE, "up", "--wait", "--wait-timeout", "60", "api", timeout=90)
    button("Refresh").click()
    page.get_by_label("Review feedback").fill("Checked examples")
    button("Approve").click()
    deadline = time.monotonic() + 25
    page.get_by_text("approved", exact=True).first.wait_for()
    while not button("Download ZIP").is_visible():
        if time.monotonic() >= deadline:
            raise AssertionError("Approval and checks did not activate the release")
        button("Refresh").click()
        page.wait_for_timeout(500)
    with page.expect_download() as download:
        button("Download ZIP").click()
    assert download.value.suggested_filename == "meeting-summary-1.0.0.zip"
    with ZipFile(download.value.path()) as archive:
        assert archive.read("SKILL.md").decode() == sample
    button("Add to My installs").click()
    button("Remove from installs").wait_for()
    page.get_by_text("Checked examples", exact=True).wait_for()
    page.get_by_text("Initial release", exact=True).wait_for()
    page.get_by_role("link", name="New version").click()
    page.locator('[name="version"]').fill("1.1.0")
    page.locator('[name="name"]').fill("Changed name")
    page.get_by_label("SKILL.md content").fill("Changed instructions")
    button("Submit for review").click()
    page.get_by_label("Compare with").select_option(label="v1.0.0")
    page.locator("details").filter(has_text="SKILL.md").locator("summary").click()
    comparison = page.locator("details").filter(has_text="SKILL.md")
    assert sample in comparison.text_content()
    assert "Changed instructions" in comparison.inner_text()
    page.get_by_label("Version history").select_option(label="v1.0.0 · released")
    page.get_by_role("link", name="Restore as new version").click()
    version = page.locator('[name="version"]')
    version.wait_for()
    assert not version.input_value()
    assert page.locator('[name="name"]').input_value() == "Meeting summary"
    assert page.get_by_label("SKILL.md content").input_value() == sample
    assert page.get_by_placeholder("One per line").input_value() == "Mira\nThursday"
    version.fill("1.1.0")
    button("Submit for review").click()
    page.get_by_text("Choose a new version number.", exact=True).wait_for()
    version.fill("1.2.0")
    button("Submit for review").click()
    button("Approve").wait_for()
    assert page.get_by_label("Version history").locator("option:checked").inner_text() == "v1.2.0 · pending"
    page.get_by_text("v1.0.0", exact=True).first.wait_for()
    page.locator('nav a[href="#installs"]').click()
    page.get_by_text("Meeting summary", exact=True).wait_for()
    layout()
    page.set_viewport_size({"width": 390, "height": 844})
    layout()
    button("Navigation").click()
    button("Sign out").click()
    button("Sign in").wait_for()


def main():
    signal.signal(signal.SIGTERM, shutdown)
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose(*FIXTURE, "-f", "tests/strict.yaml", "up", "--build", "--wait", "--wait-timeout", "100", timeout=400)
        url = "http://" + compose(*FIXTURE, "port", "web", "8080")
        secret = compose("exec", "-T", "api", "python", "-m", "identity")
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), timeout=20000)
            try:
                page = browser.new_page(base_url=url, viewport={"width": 1360, "height": 880})
                page.set_default_timeout(10000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                journey(page, secret)
                assert not errors, errors
            finally:
                browser.close()
    finally:
        compose(*FIXTURE, "down", "--volumes", "--rmi", "local", timeout=90)
    print("Portal journey passed")


if __name__ == "__main__":
    main()
