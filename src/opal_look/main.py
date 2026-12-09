"""`python -m opal_look` / `opal-look` entry point."""

from __future__ import annotations

import argparse
import os


def _baseline() -> dict[str, object]:
    from .settings import ServiceSettings

    values = {
        "OPAL_LOOK_HOST": "127.0.0.1",
        "OPAL_LOOK_PORT": 8002,
        "OPAL_LOOK_DATA_DIR": "data",
        "OPAL_LOOK_TOKEN": "<set-a-token>",
    }
    values.update({f"OPAL_LOOK_{key.upper()}": value for key, value in ServiceSettings().model_dump().items()})
    return values


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="opal-look service")
    parser.add_argument("--env-file")
    parser.add_argument("--no-env-file", action="store_true")
    parser.add_argument("--host", help="Bind address (overrides OPAL_LOOK_HOST)")
    parser.add_argument("--port", type=int,
                        help="Bind port (overrides OPAL_LOOK_PORT)")
    parser.add_argument("--data-dir",
                        help="Data directory (overrides OPAL_LOOK_DATA_DIR)")
    args = parser.parse_args(argv)

    import uvicorn

    from . import service_control
    from .bootstrap import BootstrapArgs, BootstrapError, resolve_bootstrap
    from .dotenv import DotenvError, prepare

    try:
        prepare(env_file=args.env_file, no_env_file=args.no_env_file, baseline=_baseline())
    except DotenvError as exc:
        parser.error(str(exc))

    # Explicit CLI arguments sit above .env/environment: publishing them as
    # OPAL_LOOK_* environment values after prepare() keeps one resolution
    # path while honoring the invocation layer's precedence.
    if args.host is not None:
        os.environ["OPAL_LOOK_HOST"] = args.host
    if args.port is not None:
        os.environ["OPAL_LOOK_PORT"] = str(args.port)
    if args.data_dir is not None:
        os.environ["OPAL_LOOK_DATA_DIR"] = args.data_dir
    try:
        bootstrap = resolve_bootstrap(BootstrapArgs(
            host=args.host, port=args.port, data_dir=args.data_dir))
    except BootstrapError as exc:
        parser.error(str(exc))
    from .auth import assert_bind_allowed, env_token

    # Non-loopback deployments require bearer auth (v1.5 security boundary).
    assert_bind_allowed(bootstrap.host, env_token())
    # A restarted child waits for its predecessor to release the port.
    wait_pid = os.environ.get(service_control.WAIT_PID_ENV)
    if wait_pid and wait_pid.isdigit():
        service_control.wait_for_death(int(wait_pid))
    service_control.ensure_pidfile()
    try:
        uvicorn.run(
            "opal_look.app:create_app",
            factory=True,
            host=bootstrap.host,
            port=bootstrap.port,
        )
    finally:
        service_control.release_pidfile()


if __name__ == "__main__":
    main()
