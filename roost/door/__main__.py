"""Entry point: ``python -m roost.door serve`` runs the certificate door on ``127.0.0.1:18805``.

Beside it: ``setup`` (the relay, on this Mac's side only), ``launchd write-door|write-tunnel <plist>``
(the two agents ``make door-install`` loads) and ``server-commands`` (the two scripts for the relay server,
kept as 0600 files and printed for the owner to read, with the line that runs each; nothing is run).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import resource
import sys
from collections.abc import Sequence
from pathlib import Path

from roost.config import load_config
from roost.constants import DOOR_LOG_FILE, DOOR_NOFILE_TARGET, DOOR_PORT, GATEWAY_PORT
from roost.door.launchd import render_door_plist, render_tunnel_plist, venv_python, write_plist
from roost.door.paths import DoorError, DoorPaths, RelayConfig, door_paths, read_relay
from roost.door.server import serve
from roost.door.server_commands import server_commands, write_scripts
from roost.door.setup import RESTART_STEPS, known_hosts_steps, read_public_key, setup_relay
from roost.log_rotation import LOG_FORMAT, install_process_log, logs_dir_for

logger = logging.getLogger(__name__)

_LOG_FILE = DOOR_LOG_FILE
_DOOR_LOGGER = "roost.door"
_SERVE = "serve"
_SETUP = "setup"
_LAUNCHD = "launchd"
_WRITE_DOOR = "write-door"
_WRITE_TUNNEL = "write-tunnel"
_SERVER_COMMANDS = "server-commands"


def raise_file_limit() -> None:
    """Raise the soft open-files limit to ``min(hard, DOOR_NOFILE_TARGET)``. Best effort: a failure is logged."""
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = DOOR_NOFILE_TARGET if hard == resource.RLIM_INFINITY else min(hard, DOOR_NOFILE_TARGET)
        if soft != resource.RLIM_INFINITY and soft < target:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
    except (OSError, ValueError) as exc:
        logger.warning("door: could not raise the open-files limit (%s); carrying on", type(exc).__name__)


async def run(paths: DoorPaths, *, listen_port: int = DOOR_PORT, upstream_port: int = GATEWAY_PORT) -> None:
    """Serve until cancelled."""
    server = await serve(paths, listen_port=listen_port, upstream_port=upstream_port)
    host, port = server.sockets[0].getsockname()[:2]
    logger.info("door: listening on %s:%s", host, port)
    async with server:
        await server.serve_forever()


def _add_places(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--data-dir", type=Path, default=None, help="Roost's data folder (default: the configured one)")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m roost.door", description="The phone's certificate door.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(_SERVE, help="run the door in front of the gateway")
    setup = commands.add_parser(_SETUP, help="set the relay up on this Mac (never connects to the server)")
    setup.add_argument("--host", required=True, help="the relay's IP address or host name")
    setup.add_argument("--port", required=True, type=int, help="the port phones reach on the relay")
    setup.add_argument("--tunnel-port", required=True, type=int, help="the tunnel's inner port on the relay")
    setup.add_argument("--ssh-user", default=None,
                       help="the user the tunnel signs in as on the relay (default: a random plain name)")
    setup.add_argument("--unit", default=None,
                       help="the relay's systemd unit name (default: a random plain name)")
    _add_places(setup)
    launchd = commands.add_parser(_LAUNCHD, help="write a launchd agent's plist")
    launchd.add_argument("action", choices=(_WRITE_DOOR, _WRITE_TUNNEL))
    launchd.add_argument("plist", type=Path)
    _add_places(launchd)
    _add_places(commands.add_parser(_SERVER_COMMANDS, help="show the relay server's two scripts and how to run them (runs nothing)"))
    return parser


def _paths_for(args: argparse.Namespace) -> DoorPaths:
    return door_paths(args.data_dir if args.data_dir is not None else load_config().database_dir)


def _relay_or_refuse(paths: DoorPaths) -> RelayConfig:
    relay = read_relay(paths)
    if relay is None:
        raise DoorError("The relay is not set up yet. Run `python -m roost.door setup` first.")
    return relay


def _run_setup(args: argparse.Namespace) -> None:
    home = args.home if args.home is not None else Path.home()
    paths = _paths_for(args)
    notes = setup_relay(paths, home, host=args.host, port=args.port, tunnel_port=args.tunnel_port,
                        ssh_user=args.ssh_user, unit=args.unit)
    steps = known_hosts_steps(paths, _relay_or_refuse(paths))
    sys.stdout.write(f"The relay is set up on this Mac. Nothing was sent to the server.\nNotes: {notes}\n\n{steps}"
                     f"\n{RESTART_STEPS}")


def _run_launchd(args: argparse.Namespace) -> None:
    paths = _paths_for(args)
    if args.action == _WRITE_DOOR:
        home = args.home if args.home is not None else Path.home()
        content = render_door_plist(paths, venv_python(home))
    else:
        content = render_tunnel_plist(paths, _relay_or_refuse(paths))
    target = args.plist.expanduser()
    write_plist(target, content)
    sys.stdout.write(f"Wrote {target}\n")


def _run_server_commands(args: argparse.Namespace) -> None:
    paths = _paths_for(args)
    relay = _relay_or_refuse(paths)
    public_key = read_public_key(paths)
    write_scripts(paths, relay, public_key)
    sys.stdout.write(server_commands(paths, relay, public_key))


_ONE_SHOT = {_SETUP: _run_setup, _LAUNCHD: _run_launchd, _SERVER_COMMANDS: _run_server_commands}


def _serve() -> int:
    config = load_config()
    logging.basicConfig(level=config.log_level.upper(), format=LOG_FORMAT)
    install_process_log(logs_dir_for(config.database_dir), _LOG_FILE, config.log_level,
                        fallback_dir=config.database_dir / "logs")
    logging.getLogger(_DOOR_LOGGER).setLevel(logging.INFO)  # where it listens and each refusal, whatever the level
    raise_file_limit()
    try:
        asyncio.run(run(door_paths(config.database_dir)))
    except DoorError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == _SERVE:
        return _serve()
    try:
        _ONE_SHOT[args.command](args)
    except DoorError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    except OSError as exc:
        sys.stderr.write(f"That could not be written: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
