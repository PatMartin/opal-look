# OPAL Look — configuration reference

This document describes how opal-look resolves, stores, and manages
configuration. It reflects the implementation, not intended behavior.

## Layers and precedence

```
explicit service CLI arguments          (--host / --port / --data-dir)
        ↓
OS environment variables                (OPAL_LOOK_*)
        ↓
.env file                               (optional; loaded via python-dotenv)
        ↓
stored configuration                    (SQLite: settings, profiles,
                                         engines, managed snapshot)
        ↓
application defaults                    (opal_look.settings.ServiceSettings)
        ↓
effective configuration                 (validated ServiceSettings)
```

Rules:

- Higher layers override lower layers; resolution is deterministic.
- `load_dotenv(override=False)` — a real environment variable is never
  overwritten by `.env`. `.env` is optional; nothing requires it.
- Only **explicitly supplied** CLI arguments override the environment;
  unspecified arguments leave the environment in charge.
- `OPAL_LOOK_*` variables matching a registered setting key apply as a
  **read-time overlay** — they are validated on every read and never
  written to the store, so they take precedence over persisted overrides
  without destroying them (`source` reports `environment`/`dotenv` and a
  mask warning is returned when a persisted value is hidden).
- Values that fail validation for a recognized variable are rejected
  with a logged warning; they are never silently applied.
- The settings layer carries flat keys only today; if hierarchical
  settings are added, `OPAL_LOOK_<GROUP>__<KEY>` (double underscore) is
  the reserved nested delimiter.

## Stored vs effective configuration

**Stored configuration** is the persistent, user-managed state in
`data/opal-look.db`: `setting_overrides`, `profiles`, `engines`, the
managed snapshot, and the global configuration revision (the ETag).
Every mutation is validated against the whole schema and applied
atomically under `If-Match` inside one transaction — a failed
`config load` leaves the previous configuration fully intact.

**Effective configuration** is what a request actually sees: defaults
under stored overrides under `.env`/environment overlays. Temporary
overlays are never implicitly persisted. `GET
/api/v1/config/setting/{key}` reports the full provenance per key:
`value` (effective), `configured_value` (stored), `default`, `source`,
`has_override`, and mask warnings.

## Environment variables

| Variable | Purpose | Layer |
|---|---|---|
| `OPAL_LOOK_HOST` / `OPAL_LOOK_PORT` | bind address (`127.0.0.1:8002`) | bootstrap (restart) |
| `OPAL_LOOK_DATA_DIR` | SQLite + artifacts (`./data`) | bootstrap (restart) |
| `OPAL_LOOK_TOKEN` | bearer auth for `/api/v1`; unset = loopback dev | bootstrap (restart) |
| `OPAL_LOOK_CONFIG` | YAML/JSON snapshot applied to stored config at boot when changed | deployment seed |
| `OPAL_LOOK_CRED_<REF>` | RTSP `user:pass` for `credential_ref` | secret (env only) |
| `OPAL_LOOK_ENGINE_YOLO_*` | remote engine wiring; `BASE_URL` registers, `TOKEN` stays env-only | deployment (restart) |
| `OPAL_LOOK_<SETTING>` | any `/api/v1/config/setting/` key, uppercase | overlay (dynamic) |
| `OPAL_DOTENV_FILE` / `OPAL_NO_DOTENV` | dotenv policy propagation | bootstrap |

`OPAL_LOOK_CONFIG` semantics: the file must be a complete
`OpalConfigSnapshot` document (same envelope `config save --out`
produces). At startup its SHA-256 is compared to the last applied seed;
unchanged files are skipped, changed files replace stored configuration
after full snapshot validation. A missing, unreadable, malformed, or
invalid file fails startup — an explicit pointer is never ignored.

## Dynamic vs restart-required settings

All ten `/api/v1/config/setting/` keys are **dynamic**: they resolve at
read time (`restart_required`/`pending_restart` are honestly `false`).
Bootstrap values — bind host/port, data dir, bearer token, engine
wiring, `OPAL_LOOK_CONFIG` — are read once at startup and **require a
restart** to change. They are intentionally not registered setting keys.

## Snapshot files (YAML)

YAML is the persistent configuration document format:

```bash
opal-look config save --out look.yaml   # atomic write
opal-look config validate --in look.yaml
opal-look config load   --in look.yaml
```

`--in` also accepts legacy `.json` snapshots (`yaml.safe_load` parses
both). Snapshots contain desired configuration only — settings,
profiles, engine options, desired models — never secrets, streams,
sessions, media, or runtime ids. Writes are atomic (temp file + rename),
so a failed write never corrupts an existing file.

## Configuration management

REST (kernel contract): `GET /api/v1/config/setting/`,
`GET|PUT|DELETE /api/v1/config/setting/{key}`,
`POST /api/v1/config/{save,load,validate}` — all mutations require
`If-Match` on the strong configuration ETag. The CLI
(`opal-look config setting …`, `config save|load|validate`) and the SPA
are thin clients over exactly these endpoints — there is one
configuration implementation.

## Secrets

Secrets are environment-only and never enter stored configuration,
snapshots, logs, error bodies, or generated `.env` files (redacted
there). `.env` is gitignored; `.env.example` holds only placeholders.
There is deliberately no `--token` CLI flag — secrets do not ride argv.

## Embedded use

`create_app(data_dir=…, store=…, auth_token=…)` takes everything as
parameters; importing `opal_look` performs no `.env` loading, file
creation, or environment mutation (`dotenv.prepare()` runs only in the
service/CLI entry points). Each app owns its Store and engine registry,
so multiple independent instances coexist in one process. `OPAL_LOOK_*`
overlays and `OPAL_LOOK_CONFIG` are process-scoped deployment inputs and
apply equally to every instance that reads them.
