"""The door's two launchd agents on the Mac: the door itself, and the SSH tunnel out to the relay.

``make door-install`` writes both plists and bootstraps them. Like the keeper's agent
(``roost/keeper/launchd.py``): launchd never expands ``~``, so every path is absolute, and macOS TCC
blocks launchd jobs from ``~/Desktop``, so nothing here may sit under a ``Desktop`` folder. The door
runs from the keeper's venv, ``~/Roost/venv``.

The tunnel is plain ``/usr/bin/ssh`` (reading no ssh config file) with a remote forward: the relay's inner port, on the relay's own
127.0.0.1, leads back to the door on this Mac's 127.0.0.1. It only ever talks to a server whose host
key is already in the door's own ``known_hosts`` file.
"""

from __future__ import annotations

import os
import plistlib
from pathlib import Path

from roost.constants import (
    DOOR_LAUNCHD_LABEL,
    DOOR_LOG_FILE,
    DOOR_PLIST_MODE,
    DOOR_PORT,
    DOOR_SSH_PROGRAM,
    DOOR_TUNNEL_ALIVE_COUNT_MAX,
    DOOR_TUNNEL_ALIVE_INTERVAL_S,
    DOOR_TUNNEL_LABEL,
    DOOR_TUNNEL_LOG_FILE,
    DOOR_TUNNEL_THROTTLE_S,
)
from roost.door.paths import DoorError, DoorPaths, RelayConfig
from roost.log_rotation import logs_dir_for

DOOR_LABEL = DOOR_LAUNCHD_LABEL
TUNNEL_LABEL = DOOR_TUNNEL_LABEL

_ROOST_DIRNAME = "Roost"
_TCC_BLOCKED_DIRNAME = "Desktop"
_LOOPBACK = "127.0.0.1"


def venv_python(home: Path) -> Path:
    """The keeper's venv python, which the door runs from: ``<home>/Roost/venv/bin/python``."""
    return home / _ROOST_DIRNAME / "venv" / "bin" / "python"


def _checked(*paths: Path) -> None:
    for path in paths:
        if not path.is_absolute():
            raise DoorError(f"{path} must be an absolute path: launchd never expands one.")
        if _TCC_BLOCKED_DIRNAME in path.parts:
            raise DoorError(f"{path} is under a {_TCC_BLOCKED_DIRNAME} folder, where macOS blocks launchd jobs.")


def _log(paths: DoorPaths, name: str) -> Path:
    return logs_dir_for(paths.root.parent) / name


def tunnel_arguments(paths: DoorPaths, relay: RelayConfig) -> list[str]:
    """The tunnel's whole command line. No shell ever reads it."""
    return [
        DOOR_SSH_PROGRAM, "-N", "-T",
        "-F", "none",  # no ~/.ssh/config or system ssh_config: nothing there may add a forward or a ProxyCommand
        "-i", str(paths.ssh_key),
        "-o", "IdentitiesOnly=yes",
        "-o", "ExitOnForwardFailure=yes",
        "-o", f"ServerAliveInterval={DOOR_TUNNEL_ALIVE_INTERVAL_S}",
        "-o", f"ServerAliveCountMax={DOOR_TUNNEL_ALIVE_COUNT_MAX}",
        "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={paths.known_hosts}",
        "-o", "GlobalKnownHostsFile=/dev/null",  # only the door's own known_hosts is trusted
        "-R", f"{_LOOPBACK}:{relay.tunnel_port}:{_LOOPBACK}:{DOOR_PORT}",
        f"{relay.ssh_user}@{relay.host}",
    ]


def render_door_plist(paths: DoorPaths, python: Path) -> bytes:
    """The door's agent: ``python -m roost.door serve``, started at login and whenever it stops."""
    log = _log(paths, DOOR_LOG_FILE)
    _checked(python, paths.root, log)
    return plistlib.dumps({
        "Label": DOOR_LABEL,
        "ProgramArguments": [str(python), "-m", "roost.door", "serve"],
        "EnvironmentVariables": {"ROOST_DATA_DIR": str(paths.root.parent)},
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    })


def render_tunnel_plist(paths: DoorPaths, relay: RelayConfig) -> bytes:
    """The tunnel's agent: ssh's remote forward to the relay, started again (slowly) whenever it falls."""
    log = _log(paths, DOOR_TUNNEL_LOG_FILE)
    _checked(paths.ssh_key, paths.known_hosts, log)
    return plistlib.dumps({
        "Label": TUNNEL_LABEL,
        "ProgramArguments": tunnel_arguments(paths, relay),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": DOOR_TUNNEL_THROTTLE_S,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    })


def write_plist(target: Path, content: bytes) -> None:
    """Write a rendered plist to ``target`` (0644) whole or not at all: a temp file beside it, then a swap."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(content)
        temp.chmod(DOOR_PLIST_MODE)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
