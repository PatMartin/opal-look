"""Snapshot files: YAML serialization + optional boot-time seeding.

YAML is the persistent configuration *document* format for opal-look.
``config save --out`` writes it, ``config load --in``/``validate --in``
read it (``yaml.safe_load`` also parses JSON, so older ``.json``
snapshots keep working), and ``OPAL_LOOK_CONFIG=<file>`` may point a
deployment at a snapshot applied to the stored configuration at boot.

Boot seeding is idempotent: the file's content hash is recorded, so an
unchanged file is never re-applied (no revision bump, no regenerated
profile ids). A changed file replaces stored configuration under the
same whole-snapshot validation as ``config load`` — it is desired state,
authoritative at boot, in the same spirit as env-declared engines.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml

_log = logging.getLogger(__name__)

CONFIG_FILE_ENV = "OPAL_LOOK_CONFIG"
_SEEDED_HASH_KEY = "config_file_seed_sha256"


class SnapshotFileError(ValueError):
    """A snapshot file is missing, unreadable, or malformed."""


def dumps(snapshot: Any) -> str:
    """Deterministic human-readable YAML for one snapshot document."""
    return yaml.safe_dump(
        snapshot, sort_keys=False, allow_unicode=True,
        default_flow_style=False, width=120,
    )


def loads(text: str) -> Any:
    """Parse a YAML/JSON snapshot document (safe loader)."""
    return yaml.safe_load(text)


def write_snapshot_file(path: str | os.PathLike[str], snapshot: Any) -> None:
    """Atomically write a YAML snapshot: temp file + rename, fsync first.

    The target is only ever replaced by a complete, fully written file —
    a failed write leaves any pre-existing snapshot untouched.
    """
    target = Path(path)
    data = dumps(snapshot).encode("utf-8")
    fd, tmp = tempfile.mkstemp(
        dir=str(target.parent or "."), prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_snapshot_file(path: str | os.PathLike[str]) -> Any:
    """Load one YAML/JSON snapshot file; distinguishes failure causes."""
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SnapshotFileError(f"snapshot file not found: {target}") from None
    except OSError as exc:
        raise SnapshotFileError(
            f"snapshot file is not readable: {target}: {exc}") from exc
    try:
        return loads(text)
    except yaml.YAMLError as exc:
        raise SnapshotFileError(
            f"snapshot file is malformed: {target}: {exc}") from exc


def seed_config_file(store, registry, environ: dict[str, str] | None = None
                     ) -> bool:
    """Apply ``OPAL_LOOK_CONFIG`` to stored configuration when changed.

    Returns True when a new snapshot was applied. No-ops when the variable
    is unset or the file content hash matches the last applied seed.
    Raises SnapshotFileError for missing/unreadable/malformed files and
    ConfigFileValidationError for snapshots failing contract validation —
    an explicit pointer means an explicit failure, never silent config.
    """
    env = os.environ if environ is None else environ
    raw = env.get(CONFIG_FILE_ENV)
    if raw is None or not raw.strip():
        return False
    path = Path(raw.strip()).expanduser()
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise SnapshotFileError(
            f"{CONFIG_FILE_ENV} file not found: {path}") from None
    except OSError as exc:
        raise SnapshotFileError(
            f"{CONFIG_FILE_ENV} file is not readable: {path}: {exc}") from exc

    digest = hashlib.sha256(content).hexdigest()
    if store.meta.get(_SEEDED_HASH_KEY) == digest:
        return False
    try:
        snapshot = loads(content.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise SnapshotFileError(
            f"{CONFIG_FILE_ENV} file is malformed: {path}: {exc}") from exc

    from .configuration import apply_snapshot, validate_snapshot

    errors, warnings = validate_snapshot(store, snapshot, registry)
    if errors:
        summary = "; ".join(e["message"] for e in errors[:4])
        raise SnapshotFileError(
            f"{CONFIG_FILE_ENV} snapshot is invalid: {summary}")
    for warning in warnings:
        _log.warning("%s: %s", path, warning["message"])
    with store.write_txn():
        apply_snapshot(store, snapshot, registry)
        store.meta.set(_SEEDED_HASH_KEY, digest)
        store.bump_revision()
    _log.info("applied %s=%s configuration snapshot", CONFIG_FILE_ENV, path)
    return True
