"""Bootstrap (invocation/deployment) configuration.

The service entry point resolves four deployment values: bind host/port,
data directory, and the bearer token (token stays environment-only via
``opal_look.auth.env_token`` — secrets never ride argv). Sources, highest
precedence first:

    explicit CLI arguments  >  OS environment  >  .env file  >  defaults

``.env`` values reach this layer through ``os.environ`` after
``dotenv.prepare()`` runs (``load_dotenv(override=False)`` keeps real
environment variables ahead of file values). Only explicitly supplied CLI
arguments win; unspecified arguments leave the environment in charge.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ENV_HOST = "OPAL_LOOK_HOST"
ENV_PORT = "OPAL_LOOK_PORT"
ENV_DATA_DIR = "OPAL_LOOK_DATA_DIR"


class BootstrapError(ValueError):
    """Invalid bootstrap configuration (env var or CLI argument)."""


class BootstrapConfig(BaseModel):
    """Validated deployment settings for one service invocation."""
    model_config = ConfigDict(extra="forbid")

    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8002, ge=1, le=65535)
    data_dir: Path = Field(default=Path("data"))


@dataclass(frozen=True)
class BootstrapArgs:
    """Explicitly supplied invocation overrides; None = not supplied."""

    host: str | None = None
    port: int | None = None
    data_dir: str | None = None


def resolve_bootstrap(
    args: BootstrapArgs | None = None,
    environ: dict[str, str] | None = None,
) -> BootstrapConfig:
    """Resolve and validate bootstrap config from CLI args + environment.

    Raises BootstrapError with an actionable message when a recognized
    value is malformed (e.g. a non-integer OPAL_LOOK_PORT) rather than
    surfacing a bare ValueError deep inside startup.
    """
    env = os.environ if environ is None else environ
    args = args or BootstrapArgs()
    supplied: dict[str, object] = {}

    host = args.host if args.host is not None else env.get(ENV_HOST)
    if host is not None:
        supplied["host"] = host
    port: object = args.port if args.port is not None else env.get(ENV_PORT)
    if port is not None:
        supplied["port"] = port
    data_dir = (
        args.data_dir if args.data_dir is not None else env.get(ENV_DATA_DIR)
    )
    if data_dir is not None:
        supplied["data_dir"] = data_dir

    try:
        return BootstrapConfig.model_validate(supplied)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise BootstrapError(f"invalid bootstrap configuration: {details}") from exc
