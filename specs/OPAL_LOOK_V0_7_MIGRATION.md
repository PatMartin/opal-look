# OPAL Look v0.7.0 migration ledger

Clean-cutover migration from `opal_look_v0.6.0.yaml` + kernel 0.6.0
to `opal_look_v0.7.0.yaml` + kernel 0.7.0 (36 ops / 29 paths; strict
audit `RESULT: CONFORMANT`).

## Pinned inputs

- Contract: `openapi/opal_look_v0.7.0.yaml` (`info.version: '0.7.0'`,
  sha256 `fc2c9dc80c4cc0f64f3e03b0a8004f71b950e60d94ad8937a0d157f4222daf5a`).
- Kernel: `openapi/shared/opal_kernel.yaml` (`info.version: '0.7.0'`,
  sha256 `cb8ae67d1588bf4f67f89840621246305b3ebc550d0480d4b5aaee4d4f79a438`).
- Engine spec: `openapi/engines/opal_look_yolo_v0.1.0.yaml` — unchanged;
  it mounts kernel pathItems by relative path and resolves against
  kernel 0.7.0 with no edits.
- Audit: `.venv/Scripts/python -m opal_look.contract_audit`
  (`--strict` gate, `--json` machine-readable).

## Contract delta (v0.6.0 → v0.7.0), verified by full diff

Version-only re-pin. The Look contract and the kernel are byte-identical
to their 0.6.0 predecessors except `info.version: '0.6.0' → '0.7.0'`.
No path, operation, schema, parameter, header, error, or side-effect
changes; no inherited kernel changes. The 0.7.0 contract still ships no
`x-opal-cli` descriptors (retired in kernel 0.5.0), so no CLI mapping
work was required.

## Re-pinned surfaces

- `src/opal_look/constants.py` — `CONTRACT_VERSION` `0.6.0 → 0.7.0`;
  `GET /` now reports `contract_version: "0.7.0"`.
- `src/opal_look/contract_audit.py` — `DEFAULT_CONTRACT` and user-facing
  strings point at `opal_look_v0.7.0.yaml`.
- `src/opal_look_cli/cli.py` — docstring and Typer `help` read v0.7.0.
- `tests/test_contract_audit.py`, `tests/test_health.py` — pin path and
  version assertions updated; test renamed to
  `test_pinned_contract_exists_and_is_v0_7`.
- `pyproject.toml`, `README.md`, `docs/COOKBOOK.md` — contract
  references updated.

Historical change-attribution comments that name 0.6.0 as the version
that *made* a change (retired health pathItems, moved settings, dropped
snapshot personas, kernel x-opal-cli retirement) are left as-is — they
record history, not the current pin.

## Retired surfaces

None. The `openapi/opal_look_v0.6.0.yaml` pin file itself is removed
(clean cut; callers pin `v0.7.0`).

## Changed semantics

None. Runtime behavior is identical; only reported contract identity
changed.

## Storage migrations

None. `format_version` and all stored data are untouched.

## Sibling impact

- `openapi/engines/opal_look_yolo_v0.1.0.yaml` resolves cleanly against
  kernel 0.7.0 (path refs, no version pin); no reconciliation needed.
- `vendor/opal-api/opal_look.yaml` remains the v1.4.0 historical
  reference (read-only).

## Caller migration notes

- Pin/file references `opal_look_v0.6.0.yaml` → `opal_look_v0.7.0.yaml`.
- Any consumer asserting `contract_version == "0.6.0"` on `GET /` must
  expect `"0.7.0"`. No REST path, payload, error, or CLI spelling changed.
