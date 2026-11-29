"""Persona catalog retirement (v0.6.0).

Kernel 0.6.0 removes the persona_collection/item/validate pathItems and
redefines `persona` as a plain string request field (OpalPersona) that
Look does not declare. The whole /api/v1/persona surface is retired;
existing databases keep their personas table untouched (rows preserved,
no destructive drop).
"""


def test_persona_routes_retired(client):
    for method, path in (
            ("get", "/api/v1/persona/"),
            ("post", "/api/v1/persona/"),
            ("get", "/api/v1/persona/amy"),
            ("patch", "/api/v1/persona/amy"),
            ("delete", "/api/v1/persona/amy"),
            ("post", "/api/v1/persona/amy/validate")):
        kwargs = {"headers": {"If-Match": "*"}}
        if method in ("post", "patch"):
            kwargs["json"] = {"persona_id": "amy", "name": "Amy"}
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code in (404, 405), (method, path,
                                                resp.status_code)


def test_personas_table_survives_in_old_db(tmp_path):
    """An existing personas table is left in place unread - the surface is
    retired but user data is never dropped."""
    import sqlite3
    from opal_look.app import create_app
    from fastapi.testclient import TestClient

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db = sqlite3.connect(data_dir / "opal-look.db")
    db.executescript(
        """
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE personas (
            persona_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            voice_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            origin TEXT NOT NULL DEFAULT 'local',
            created_at TEXT,
            updated_at TEXT
        );
        INSERT INTO personas (persona_id, name)
        VALUES ('legacy', 'Legacy');
        """)
    db.close()

    with TestClient(create_app(data_dir=data_dir)) as c:
        assert c.get("/api/v1/persona/legacy").status_code == 404

    db = sqlite3.connect(data_dir / "opal-look.db")
    rows = db.execute(
        "SELECT persona_id, name FROM personas").fetchall()
    db.close()
    assert rows == [("legacy", "Legacy")]
