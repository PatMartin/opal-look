def test_list_engines_includes_synthetic(client):
    resp = client.get("/api/v1/engine/")
    assert resp.status_code == 200
    assert resp.headers["etag"].startswith('"')
    engines = {e["engine_id"]: e for e in resp.json()}
    assert "synthetic" in engines
    eng = engines["synthetic"]
    assert eng["enabled"] is True
    assert eng["available"] is True
    assert eng["state"] == "ready"
    assert {t["task"] for t in eng["tasks"]} == {"detection"}
    assert eng["version"]
    assert eng["metadata"]["adapter"] == "synthetic"
    assert eng["device_types"] == ["cpu"]
    assert "seed" in eng["options_schema"]["properties"]


def test_get_engine(client):
    resp = client.get("/api/v1/engine/synthetic")
    assert resp.status_code == 200
    body = resp.json()
    for field in ("engine_id", "name", "version", "enabled", "available",
                  "state", "tasks", "device_types", "options_schema",
                  "options", "metadata"):
        assert field in body
    assert resp.headers["etag"].startswith('"')


def test_get_unknown_engine_404(client):
    resp = client.get("/api/v1/engine/nope")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_patch_engine_requires_if_match(client):
    resp = client.patch("/api/v1/engine/synthetic", json={"enabled": False})
    assert resp.status_code == 428


def test_patch_engine_disable_and_enable(client):
    resp = client.patch(
        "/api/v1/engine/synthetic", json={"enabled": False}, headers={"If-Match": "*"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is False
    assert body["state"] == "disabled"

    resp = client.patch(
        "/api/v1/engine/synthetic", json={"enabled": True}, headers={"If-Match": "*"}
    )
    assert resp.json()["enabled"] is True
    assert resp.json()["state"] == "ready"


def test_patch_engine_config_unknown_key_422(client):
    resp = client.patch(
        "/api/v1/engine/synthetic",
        json={"options": {"bogus": 1}},
        headers={"If-Match": "*"},
    )
    assert resp.status_code == 422


def test_patch_engine_config_force_unavailable(client):
    resp = client.patch(
        "/api/v1/engine/synthetic",
        json={"options": {"force_unavailable": True}},
        headers={"If-Match": "*"},
    )
    assert resp.status_code == 200
    assert resp.json()["state"] == "unavailable"
    # MVP runs without AI engines: liveness and the engine catalog do not
    # depend on engine state.
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/engine/").status_code == 200


def test_patch_engine_stale_etag(client):
    resp = client.patch(
        "/api/v1/engine/synthetic",
        json={"enabled": False},
        headers={"If-Match": '"deadbeef"'},
    )
    assert resp.status_code == 412


def test_patch_engine_null_rejected(client):
    resp = client.patch(
        "/api/v1/engine/synthetic", json={"enabled": None}, headers={"If-Match": "*"}
    )
    assert resp.status_code == 422


def test_engine_validate_route_removed(client):
    """Upstream v1.5.0 has no per-engine validate operation."""
    resp = client.post("/api/v1/engine/synthetic/validate")
    assert resp.status_code in (404, 405)


def test_discover_engines(client):
    resp = client.post("/api/v1/engine/discover")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["engines"], list)
    assert isinstance(body["errors"], list)
    ids = {e["engine_id"] for e in body["engines"]}
    assert "synthetic" in ids


def test_discover_empty_catalog_is_healthy(client, monkeypatch):
    """Zero usable engines is a valid, healthy discovery result."""
    registry = client.app.state.engine_registry
    monkeypatch.setattr(registry, "_adapters", {})
    resp = client.post("/api/v1/engine/discover")
    assert resp.status_code == 200
    assert resp.json() == {"engines": [], "errors": []}


def test_engine_capabilities(client):
    resp = client.get("/api/v1/engine/synthetic/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert body["engine_id"] == "synthetic"
    assert "detection" in body["tasks"]
    assert "cpu" in body["device_types"]
    assert "engine_options" in body


def test_engine_capabilities_unknown_404(client):
    resp = client.get("/api/v1/engine/ghost/capabilities")
    assert resp.status_code == 404


def test_engine_patch_empty_body_422(client):
    """OpalEnginePatch minProperties:1 - {} is rejected."""
    assert client.patch("/api/v1/engine/synthetic", json={},
                        headers={"If-Match": "*"}).status_code == 422


def test_engine_patch_extra_keys_are_options(client):
    """additionalProperties: engine-specific keys land in config."""
    resp = client.patch("/api/v1/engine/synthetic", json={"seed": 7},
                        headers={"If-Match": "*"})
    assert resp.status_code == 200
    assert resp.json()["options"]["seed"] == 7
    assert client.patch("/api/v1/engine/synthetic",
                        json={"bogus_key": 1},
                        headers={"If-Match": "*"}).status_code == 422
