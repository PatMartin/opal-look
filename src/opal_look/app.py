"""Application factory."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from . import constants
from .access_log import AccessLogMiddleware
from .auth import BearerAuthMiddleware, env_token
from .correlation import CorrelationMiddleware
from .capture import load_capture_plugins
from .engines import (apply_env_engines, default_registry,
                        ensure_engines, load_plugin_adapters,
                        register_env_adapters)
from .errors import register_error_handlers
from .routers import (
    config, engines, hardware, health, models, predict, profiles,
    service, settings, streams,
)
from .store import Store


def default_data_dir() -> Path:
    return Path(os.environ.get("OPAL_LOOK_DATA_DIR", "data"))


def create_app(
    data_dir: Path | str | None = None,
    store: Store | None = None,
    auth_token: str | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        for rt in getattr(app.state, "stream_runtimes", {}).values():
            rt.stop()
        app.state.store.close()

    app = FastAPI(
        title="OPAL Look",
        version=constants.SERVICE_VERSION,
        # The published OpenAPI contract is authoritative; do not serve a
        # generated spec that could drift from it.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    import time as _time
    app.state.started_monotonic = _time.monotonic()
    app.state.store = store if store is not None else Store(Path(data_dir) if data_dir else default_data_dir())
    # OPAL_LOOK_<SETTING_KEY> env/.env vars form an overlay above persisted
    # setting_overrides at read time (kernel SettingRead provenance); they
    # are never written to the store.
    # Bearer token is provisioned out of band; absence = loopback dev mode.
    token = auth_token if auth_token is not None else env_token()
    if token is not None and not token.strip():
        raise ValueError("auth_token must be non-empty")
    app.state.auth_token = token.strip() if token else None
    app.state.stream_runtimes = {}
    from .store import sweep_expired
    app.state.swept = sweep_expired(app.state.store)
    # App-owned engine registry: adapter state (loaded models, probes,
    # sockets) is scoped to this app instance and never shared across apps.
    app.state.engine_registry = default_registry()
    load_plugin_adapters(app.state.engine_registry)
    register_env_adapters(app.state.engine_registry)
    load_capture_plugins()
    ensure_engines(app.state.store, app.state.engine_registry)
    # OPAL_LOOK_CONFIG=<snapshot.yaml> seeds stored configuration at boot
    # (idempotent by content hash); env-declared engines re-apply on top.
    from .snapshot_io import seed_config_file
    seed_config_file(app.state.store, app.state.engine_registry)
    apply_env_engines(app.state.store)

    # Outermost first: access log -> correlation -> bearer gate -> routes.
    app.add_middleware(BearerAuthMiddleware)
    app.add_middleware(CorrelationMiddleware)
    app.add_middleware(AccessLogMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(settings.router)
    app.include_router(engines.router)
    app.include_router(hardware.router)
    app.include_router(models.router)
    app.include_router(predict.router)
    app.include_router(streams.router)
    app.include_router(profiles.router)
    app.include_router(config.router)
    app.include_router(service.router)

    from fastapi.staticfiles import StaticFiles

    class _SpaFiles(StaticFiles):
        # No-cache: the SPA is a thin dev UI; stale cached JS masks fixes.
        async def get_response(self, path, scope):
            resp = await super().get_response(path, scope)
            resp.headers["Cache-Control"] = "no-cache"
            return resp

    app.mount("/app", _SpaFiles(directory=Path(__file__).parent / "static", html=True),
              name="app")
    return app
