"""Browser regressions against a real HTTP server with disposable SQLite storage."""

import json
import socket
import time
from threading import Thread

import httpx
import pytest
import uvicorn

from opal_look.app import create_app

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as pw:
        with pw.chromium.launch() as browser:
            yield browser


@pytest.fixture
def console(browser, tmp_path):
    token = "browser-test-token"
    server = uvicorn.Server(uvicorn.Config(
        create_app(data_dir=tmp_path, auth_token=token),
        log_level="warning", timeout_graceful_shutdown=3,
    ))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and worker.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started, "Browser test server did not start"
            with browser.new_context(base_url=url) as context, httpx.Client(
                base_url=url, headers={"Authorization": f"Bearer {token}"}, trust_env=False,
            ) as api:
                page = context.new_page()
                page.goto("/app/")
                yield page, api, token
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "Browser test server did not shut down"


def _token(page, token):
    field = page.get_by_placeholder("bearer token")
    field.fill(token)
    field.press("Tab")


def _click(page, button, method, path, *, dialog=None):
    if dialog is not None:
        page.once("dialog", dialog)
    with page.expect_response(
        lambda r: r.request.method == method and r.url.endswith(path)
    ) as pending:
        page.get_by_role("button", name=button, exact=True).click()
    return pending.value


def test_restore_managed_and_pasted_config_in_console(console):
    page, api, token = console
    page.get_by_role("button", name="config", exact=True).click()
    config = "/api/v1/config"
    unauthorized = _click(page, "save", "POST", f"{config}/save",
                          dialog=lambda d: d.accept())
    assert unauthorized.status == 401
    _token(page, token)
    saved = _click(page, "save", "POST", f"{config}/save", dialog=lambda d: d.accept())
    assert saved.ok, saved.text()
    snapshot = saved.json()["snapshot"]
    key = f"{config}/setting/max_viewers"
    original = api.get(key).json()["value"]

    def change_setting():
        current = api.get(key)
        changed = api.put(key, headers={"If-Match": current.headers["etag"]},
                          json={"value": original + 1})
        assert changed.json()["value"] == original + 1

    change_setting()
    restored = _click(page, "load managed", "POST", f"{config}/load")
    assert restored.ok, restored.text()
    assert api.get(key).json()["value"] == original

    change_setting()
    restored = _click(page, "load", "POST", f"{config}/load",
                      dialog=lambda d: d.accept(json.dumps(snapshot)))
    assert restored.ok, restored.text()
    assert api.get(key).json()["value"] == original
    playwright.expect(page.locator("#cfg-out")).to_contain_text('"applied": true')


def test_create_activate_and_remove_profile_in_console(console):
    page, api, token = console
    path = "/api/v1/profile/"
    denied = _click(page, "profiles", "GET", path)
    assert denied.status == 401
    _token(page, token)
    page.get_by_role("button", name="profiles", exact=True).click()

    created = _click(page, "add", "POST", path,
                     dialog=lambda d: d.accept('{"id":"browser-profile","name":"Browser profile"}'))
    assert created.status == 201, created.text()
    profile = path + "browser-profile"
    assert api.get(profile).json()["is_active"] is False
    activated = _click(page, "activate", "POST", profile + "/activate",
                       dialog=lambda d: d.accept("browser-profile"))
    assert activated.ok, activated.text()
    assert api.get(profile).json()["is_active"] is True
    playwright.expect(page.locator("#sec-profiles pre")).to_contain_text('"is_active": true')

    removed = _click(page, "remove", "DELETE", profile,
                     dialog=lambda d: d.accept("browser-profile"))
    assert removed.status == 204, removed.text()
    assert api.get(profile).status_code == 404


def test_open_authenticated_stream_snapshot_in_console(fake_rtsp, console):
    fake_rtsp.frames_per_open = [None]
    fake_rtsp.frame_delay = 0.02
    page, api, token = console
    _token(page, token)
    page.get_by_role("button", name="streams", exact=True).click()
    page.get_by_placeholder("rtsp://camera/live").fill("rtsp://camera.test/live")
    started = _click(page, "start", "POST", "/api/v1/stream/")
    assert started.status == 202, started.text()
    stream = f'/api/v1/stream/{started.json()["stream_id"]}'
    try:
        deadline = time.monotonic() + 5
        while api.get(stream).json()["frames_received"] == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert api.get(stream + "/snapshot").headers["content-type"] == "image/jpeg"
        _token(page, "wrong-token")
        # A context-level listener also sees requests from a newly opened tab.
        with page.context.expect_event(
            "response", predicate=lambda r: r.url.endswith(stream + "/snapshot"),
        ) as denied:
            page.once("dialog", lambda d: d.accept(d.default_value))
            page.get_by_role("button", name="snapshot", exact=True).click()
        assert denied.value.status == 401
        playwright.expect(page.locator("#toast")).to_contain_text("401")

        _token(page, token)
        with page.expect_popup() as popup, page.context.expect_event(
            "response", predicate=lambda r: r.url.endswith(stream + "/snapshot"),
        ) as snapshot:
            page.once("dialog", lambda d: d.accept(d.default_value))
            page.get_by_role("button", name="snapshot", exact=True).click()
        assert snapshot.value.ok, snapshot.value.text()
        assert snapshot.value.headers["content-type"] == "image/jpeg"
        playwright.expect(popup.value.locator("img")).to_have_js_property("naturalWidth", 16)
        assert token not in popup.value.url
    finally:
        api.post(stream + "/stop").raise_for_status()
