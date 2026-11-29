# OPAL Look v0.6.0 migration ledger

Clean-cutover migration from `opal_look_v0.5.0.yaml` + kernel 0.5.0
to `opal_look_v0.6.0.yaml` + kernel 0.6.0 (36 ops / 29 paths; strict
audit `RESULT: CONFORMANT`).

## Retired surfaces

- `GET /api/v1/health/`, `GET /api/v1/health/live`,
  `GET /api/v1/health/ready` — kernel 0.6.0 removes the `health`,
  `health_live`, `health_ready` pathItems and the `OpalHealthReport` /
  `OpalHealthProbe` schemas. There is no replacement contract health
  surface. The non-contract aliases `GET /` (service identity) and
  `GET /health` (liveness) remain for local tooling and the SPA.
- `GET|POST /api/v1/persona/`, `GET|PATCH|DELETE /api/v1/persona/{id}`,
  `POST /api/v1/persona/{id}/validate` — kernel 0.6.0 removes the
  `persona_*` pathItems, `OpalPersona{Create,Read,Ref,Update}` schemas
  and `OpalPersonaIdParameter`. `x-opal-persona` 2.0 redefines persona
  as a plain string request field (`OpalPersona`) interpreted by each
  service; Look declares no `persona` field and accepts none.
- CLI `opal-look service health` — no contract op backs it.
- CLI `persona` group (`list|add|show|update|remove|validate`).
- SPA personas view and contract-health ops buttons; the status pill
  and dashboard now poll `GET /health` and `GET /`.

## Moved surfaces

- `GET /api/v1/setting/` and `GET|PUT|DELETE /api/v1/setting/{key}`
  moved to `/api/v1/config/setting/` and `/api/v1/config/setting/{key}`
  (same kernel `settings_collection`/`settings_key` pathItems — ETag,
  If-Match 428/412 and SettingRead provenance unchanged). Clean cut:
  no aliases; the old root 404s. CLI `config setting *` and the SPA
  settings calls were repointed.

## Changed semantics

- `x-opal-snapshot.resources`: `personas` removed — snapshots now carry
  `profiles`, `engines`, `models` only. A 0.5.0-era snapshot with a
  `personas` section is an *unknown section*: `config load`/`validate`
  reject it with 422 and leave live configuration intact.
- `x-opal-mvp-rules` and `x-opal-health-details` contract extensions
  are removed (MVP rules folded into `info.description`); the module's
  MVP behavior is unchanged.
- Kernel `service_start`/`config_load` descriptions drop the
  health-readiness and persona-registry references; operations are
  otherwise byte-identical.

## Storage migrations

- No data migration. The `personas` table is no longer created for new
  databases and is never dropped from existing ones — stored persona
  rows are preserved unread (user data protected). Repository
  `repositories/personas.py`, helper `personas.py` and router
  `routers/personas.py` are retired.
- `format_version` remains `1.0.0`; snapshot resources sections shrink
  as noted above.

## Sibling impact

- `openapi/engines/opal_look_yolo_v0.1.0.yaml` (engine-side spec)
  was minimally reconciled to kernel 0.6.0 on maintainer approval:
  the `health`, `persona_collection`, `persona_item` and
  `persona_validate` mounts, `x-opal-health-details`, and the
  `personas` snapshot section were removed; the file now resolves
  cleanly (23 paths / 28 ops, no dangling `$ref`s). Its
  `info.version` remains `0.1.0` — the surface changed without a
  version bump because versioning is upstream opal-api's call.
- Residual divergence: the engine spec still mounts settings at
  `/api/v1/setting/*` (valid refs — the kernel pathItems are
  mount-agnostic) whereas Look moved them to `/api/v1/config/setting/*`.
  Flagged for upstream decision rather than assumed.

## Caller migration notes

- `GET /api/v1/setting/*` -> `GET /api/v1/config/setting/*`.
- `GET /api/v1/health/ready` liveness gating -> `GET /health`
  (non-contract); readiness reporting is gone — there is no contract
  replacement.
- `active_profile_id` (was on the health report) -> `GET
  /api/v1/profile/` and select the entry with `is_active: true`.
- Persona catalog consumers -> none; persona is an opaque string field
  only where a service declares it (Look declares none).
- `opal-look persona *` and `opal-look service health` -> retired, no
  alias.
