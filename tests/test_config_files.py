"""YAML snapshot files (snapshot_io), bootstrap resolution, and the
OPAL_LOOK_CONFIG boot-time configuration seed."""

from __future__ import annotations

import json
import os

import pytest
import yaml
from fastapi.testclient import TestClient

from opal_look.app import create_app
from opal_look.bootstrap import (
    BootstrapArgs,
    BootstrapError,
    resolve_bootstrap,
)
from opal_look.engines import default_registry, ensure_engines
from opal_look.snapshot_io import (
    CONFIG_FILE_ENV,
    SnapshotFileError,
    dumps,
    read_snapshot_file,
    seed_config_file,
    write_snapshot_file,
)
from opal_look.store import Store


def _snap(**over):
    snap = {
        "format_version": "1.0.0",
        "module": "opal-look",
        "created_at": "2026-01-01T00:00:00Z",
        "settings": {"max_viewers": 3},
        "resources": {"profiles": [], "engines": [], "models": []},
    }
    snap.update(over)
    return snap


# -- snapshot_io file helpers -------------------------------------------------


def test_dumps_is_deterministic_yaml():
    snap = _snap()
    text = dumps(snap)
    assert text == dumps(snap)
    assert yaml.safe_load(text) == snap
    assert text.startswith("format_version:")


def test_write_read_roundtrip(tmp_path):
    target = tmp_path / "cfg" / "snap.yaml"
    (tmp_path / "cfg").mkdir()
    write_snapshot_file(target, _snap())
    assert read_snapshot_file(target) == _snap()


def test_write_is_atomic_and_preserves_prior_file(tmp_path, monkeypatch):
    target = tmp_path / "snap.yaml"
    write_snapshot_file(target, _snap())
    original = target.read_bytes()

    monkeypatch.setattr(os, "replace",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        write_snapshot_file(target, _snap(settings={"max_viewers": 9}))
    assert target.read_bytes() == original
    assert not list(tmp_path.glob("*.tmp"))


def test_read_snapshot_file_failure_modes(tmp_path):
    with pytest.raises(SnapshotFileError, match="not found"):
        read_snapshot_file(tmp_path / "absent.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("{{{{", encoding="utf-8")
    with pytest.raises(SnapshotFileError, match="malformed"):
        read_snapshot_file(bad)
    with pytest.raises(SnapshotFileError, match="not readable"):
        read_snapshot_file(tmp_path)


def test_read_snapshot_file_accepts_json(tmp_path):
    target = tmp_path / "snap.json"
    target.write_text(json.dumps(_snap()), encoding="utf-8")
    assert read_snapshot_file(target)["module"] == "opal-look"


# -- OPAL_LOOK_CONFIG boot seeding --------------------------------------------


def _seeded_store(tmp_path, **env):
    store = Store(tmp_path / "data")
    registry = default_registry()
    ensure_engines(store, registry)
    environ = {CONFIG_FILE_ENV: str(env["file"])} if "file" in env else {}
    return store, registry, environ


def test_seed_unset_is_noop(tmp_path):
    store, registry, environ = _seeded_store(tmp_path)
    assert seed_config_file(store, registry, environ) is False
    store.close()


def test_seed_applies_then_idempotent(tmp_path):
    cfg = tmp_path / "look.yaml"
    write_snapshot_file(cfg, _snap())
    store, registry, environ = _seeded_store(tmp_path, file=cfg)

    assert seed_config_file(store, registry, environ) is True
    assert store.settings.entry("max_viewers")["value"] == 3
    rev = store.config_revision()
    # Same content: nothing re-applied, no revision churn.
    assert seed_config_file(store, registry, environ) is False
    assert store.config_revision() == rev
    store.close()


def test_seed_changed_file_reapplies(tmp_path):
    cfg = tmp_path / "look.yaml"
    write_snapshot_file(cfg, _snap())
    store, registry, environ = _seeded_store(tmp_path, file=cfg)
    seed_config_file(store, registry, environ)

    write_snapshot_file(cfg, _snap(settings={"max_viewers": 6}))
    assert seed_config_file(store, registry, environ) is True
    assert store.settings.entry("max_viewers")["value"] == 6
    store.close()


def test_seed_invalid_snapshot_preserves_state(tmp_path):
    cfg = tmp_path / "look.yaml"
    cfg.write_text(dumps(_snap(settings={"max_viewers": 0})),
                   encoding="utf-8")
    store, registry, environ = _seeded_store(tmp_path, file=cfg)
    rev = store.config_revision()
    with pytest.raises(SnapshotFileError, match="invalid"):
        seed_config_file(store, registry, environ)
    assert store.settings.entry("max_viewers") is None
    assert store.config_revision() == rev
    store.close()


def test_seed_missing_and_malformed_files(tmp_path):
    store, registry, environ = _seeded_store(
        tmp_path, file=tmp_path / "absent.yaml")
    with pytest.raises(SnapshotFileError, match="not found"):
        seed_config_file(store, registry, environ)

    bad = tmp_path / "bad.yaml"
    bad.write_text("{{{{", encoding="utf-8")
    store2, registry2, environ2 = _seeded_store(tmp_path, file=bad)
    with pytest.raises(SnapshotFileError, match="malformed"):
        seed_config_file(store2, registry2, environ2)
    store.close()
    store2.close()


def test_create_app_seeds_from_env_config(tmp_path, monkeypatch):
    cfg = tmp_path / "look.yaml"
    write_snapshot_file(cfg, _snap())
    monkeypatch.setenv(CONFIG_FILE_ENV, str(cfg))
    with TestClient(create_app(data_dir=tmp_path / "data")) as c:
        body = c.get("/api/v1/config/setting/max_viewers").json()
        assert body["configured_value"] == 3
        assert body["source"] == "persisted"


def test_create_app_config_seed_failure_surfaces(tmp_path, monkeypatch):
    monkeypatch.setenv(CONFIG_FILE_ENV, str(tmp_path / "absent.yaml"))
    with pytest.raises(SnapshotFileError, match="not found"):
        create_app(data_dir=tmp_path / "data")


# -- bootstrap resolution -----------------------------------------------------


def test_bootstrap_defaults():
    cfg = resolve_bootstrap(environ={})
    assert (cfg.host, str(cfg.port)) == ("127.0.0.1", "8002")
    assert str(cfg.data_dir) == "data"


def test_bootstrap_env_and_cli_precedence():
    env = {"OPAL_LOOK_HOST": "0.0.0.0", "OPAL_LOOK_PORT": "9000",
           "OPAL_LOOK_DATA_DIR": "srv"}
    cfg = resolve_bootstrap(environ=env)
    assert (cfg.host, cfg.port, str(cfg.data_dir)) == ("0.0.0.0", 9000, "srv")
    # Explicit CLI args win; unspecified args defer to the environment.
    cfg = resolve_bootstrap(BootstrapArgs(port=9100), environ=env)
    assert (cfg.host, cfg.port, str(cfg.data_dir)) == ("0.0.0.0", 9100, "srv")


def test_bootstrap_invalid_env_port_actionable():
    with pytest.raises(BootstrapError, match="port"):
        resolve_bootstrap(environ={"OPAL_LOOK_PORT": "banana"})
    with pytest.raises(BootstrapError):
        resolve_bootstrap(environ={"OPAL_LOOK_PORT": "0"})
    with pytest.raises(BootstrapError):
        resolve_bootstrap(BootstrapArgs(host=""), environ={})


def test_main_cli_args_reach_uvicorn(monkeypatch, tmp_path):
    """--host/--port/--data-dir override env and reach the server bind."""
    captured: dict = {}
    monkeypatch.setattr("uvicorn.run",
                        lambda *a, **kw: captured.update(kw))
    monkeypatch.setattr("opal_look.service_control.ensure_pidfile",
                        lambda: None)
    monkeypatch.setattr("opal_look.service_control.release_pidfile",
                        lambda: None)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPAL_LOOK_PORT", "9000")
    from opal_look.main import main

    main(["--no-env-file", "--port", "9100", "--host", "127.0.0.2",
          "--data-dir", "srv-data"])
    assert captured["host"] == "127.0.0.2"
    assert captured["port"] == 9100
    assert os.environ["OPAL_LOOK_DATA_DIR"] == "srv-data"


def test_main_invalid_env_port_is_clean_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPAL_LOOK_PORT", "banana")
    from opal_look.main import main

    with pytest.raises(SystemExit) as exc:
        main(["--no-env-file"])
    assert exc.value.code == 2
