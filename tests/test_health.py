"""Service-info aliases outside the contract + retired health surface.

v0.6.0 removes the kernel health pathItems: /api/v1/health/, /live and
/ready are gone (404). The non-contract `GET /` service identity and
`GET /health` liveness aliases remain for local tooling and the SPA.
"""


def test_service_info(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "opal-look-svc"
    assert body["version"]
    assert body["api_version"] == "v1"
    assert body["contract_version"] == "0.7.0"


def test_liveness_alias(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_info_routes_retired(client):
    """v0.1.0: /api/v1/info/ + /api/v1/info/ping stay retired."""
    assert client.get("/api/v1/info/").status_code == 404
    assert client.get("/api/v1/info/ping").status_code == 404


def test_health_routes_retired(client):
    """v0.6.0: the kernel health report and live/ready probes are gone;
    there is no contract health surface."""
    for path in ("/api/v1/health/", "/api/v1/health/live",
                 "/api/v1/health/ready"):
        assert client.get(path).status_code == 404, path


def test_spa_served(client):
    assert client.get("/app/").status_code == 200
    assert "OPAL Look" in client.get("/app/").text
    assert client.get("/app/app.js").status_code == 200
    assert client.get("/app/style.css").status_code == 200
