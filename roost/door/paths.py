"""Where the door keeps its files, and the relay's address.

Everything lives in ``<data>/door`` (mode 0700), every file 0600. The relay's
address is only ever in ``relay.json`` there: no file in the repo names it.
None of these files holds user content, so they are plain, not sealed.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from roost.constants import (
    DOOR_CA_CERT_FILE,
    DOOR_CA_KEY_FILE,
    DOOR_DEVICES_FILE,
    DOOR_DIR_MODE,
    DOOR_DIR_NAME,
    DOOR_FILE_MODE,
    DOOR_FORBIDDEN_NAME,
    DOOR_HOST_MAX_CHARS,
    DOOR_KNOWN_HOSTS_FILE,
    DOOR_PORT_MAX,
    DOOR_PORT_MIN,
    DOOR_RELAY_FILE,
    DOOR_REMOVAL_SCRIPT_FILE,
    DOOR_SERVER_CERT_FILE,
    DOOR_SERVER_KEY_FILE,
    DOOR_SETUP_SCRIPT_FILE,
    DOOR_SSH_KEY_FILE,
    DOOR_SSH_USER_MAX_CHARS,
    DOOR_UNIT_MAX_CHARS,
)

_DNS_LABEL = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")
_SSH_USER = re.compile(r"[a-z_][a-z0-9_-]*")
_UNIT = re.compile(r"[a-z][a-z0-9-]*")


class DoorError(ValueError):
    """Something about the door's files or names is wrong; the message is plain words."""


@dataclass(frozen=True)
class DoorPaths:
    """The door's folder and the files in it."""

    root: Path

    @property
    def ca_cert(self) -> Path:
        return self.root / DOOR_CA_CERT_FILE

    @property
    def ca_key(self) -> Path:
        return self.root / DOOR_CA_KEY_FILE

    @property
    def server_cert(self) -> Path:
        return self.root / DOOR_SERVER_CERT_FILE

    @property
    def server_key(self) -> Path:
        return self.root / DOOR_SERVER_KEY_FILE

    @property
    def devices(self) -> Path:
        return self.root / DOOR_DEVICES_FILE

    @property
    def relay(self) -> Path:
        return self.root / DOOR_RELAY_FILE

    @property
    def ssh_key(self) -> Path:
        return self.root / DOOR_SSH_KEY_FILE

    @property
    def known_hosts(self) -> Path:
        return self.root / DOOR_KNOWN_HOSTS_FILE

    @property
    def setup_script(self) -> Path:
        return self.root / DOOR_SETUP_SCRIPT_FILE

    @property
    def removal_script(self) -> Path:
        return self.root / DOOR_REMOVAL_SCRIPT_FILE


def door_paths(data_dir: Path) -> DoorPaths:
    return DoorPaths(root=Path(data_dir) / DOOR_DIR_NAME)


def host_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The host as an IP address, or None when it is a name."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def clean_host(host: str) -> str:
    """A relay address as it is used: trimmed and lowercased. Raises DoorError for anything else."""
    text = host.strip().lower() if isinstance(host, str) else ""
    if not text or len(text) > DOOR_HOST_MAX_CHARS:
        raise DoorError("The relay's address is missing or too long.")
    if host_address(text) is not None:
        return text
    if not all(_DNS_LABEL.fullmatch(label) for label in text.split(".")):
        raise DoorError("The relay's address must be an IP address or a host name.")
    return text


def _check_port(port: int, what: str) -> None:
    if isinstance(port, bool) or not isinstance(port, int) or not DOOR_PORT_MIN <= port <= DOOR_PORT_MAX:
        raise DoorError(f"The relay's {what} must be a number from {DOOR_PORT_MIN} to {DOOR_PORT_MAX}.")


def _names_us(text: str) -> bool:
    return DOOR_FORBIDDEN_NAME in text.lower()


def clean_ssh_user(user: str) -> str:
    """The relay's SSH user: a plain lowercase user name that says nothing of ours."""
    text = user if isinstance(user, str) else ""
    if len(text) > DOOR_SSH_USER_MAX_CHARS or not _SSH_USER.fullmatch(text):
        raise DoorError("The relay's SSH user must be a plain user name.")
    if _names_us(text):
        raise DoorError("The relay's SSH user can't have Roost's name in it.")
    return text


def clean_unit(unit: str) -> str:
    """The relay's systemd unit name: short, plain, and saying nothing of ours."""
    text = unit if isinstance(unit, str) else ""
    if len(text) > DOOR_UNIT_MAX_CHARS or not _UNIT.fullmatch(text) or _names_us(text):
        raise DoorError("The relay's unit name must be a short plain name without Roost's name in it.")
    return text


@dataclass(frozen=True)
class RelayConfig:
    """Where the relay is: its address, the port phones reach, the tunnel's port there, and the two names
    setup made for the server (the SSH user, and the systemd unit). The names exist only in ``relay.json``."""

    host: str
    port: int
    tunnel_port: int
    ssh_user: str
    unit: str

    def __post_init__(self) -> None:
        clean_host(self.host)
        _check_port(self.port, "port")
        _check_port(self.tunnel_port, "tunnel port")
        clean_ssh_user(self.ssh_user)
        clean_unit(self.unit)


_RELAY = TypeAdapter(RelayConfig)


def ensure_root(paths: DoorPaths) -> None:
    """Make the door's folder, private to the owner."""
    paths.root.mkdir(mode=DOOR_DIR_MODE, parents=True, exist_ok=True)
    os.chmod(paths.root, DOOR_DIR_MODE)


def write_private(paths: DoorPaths, target: Path, data: bytes) -> None:
    """Write one of the door's files whole or not at all: a 0600 temp file beside it, then a swap."""
    ensure_root(paths)
    temp = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, DOOR_FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, DOOR_FILE_MODE)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def read_relay(paths: DoorPaths) -> RelayConfig | None:
    """The relay's address, or None when the relay is not set up. A broken file raises DoorError.

    A file from before the unit name was kept there (no ``unit``) is refused the same way: setup makes it again.
    """
    try:
        raw = paths.relay.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return _RELAY.validate_json(raw, strict=True)
    except (ValidationError, ValueError) as exc:
        raise DoorError("The relay's settings file can't be read. Run the relay setup again.") from exc


def write_relay(paths: DoorPaths, config: RelayConfig) -> None:
    body = json.dumps(asdict(config), indent=2, sort_keys=True) + "\n"
    write_private(paths, paths.relay, body.encode("utf-8"))


def relay_origin(config: RelayConfig) -> str:
    """The address a phone uses: ``https://<host>:<port>``, lowercased."""
    host = clean_host(config.host)
    if isinstance(host_address(host), ipaddress.IPv6Address):
        host = f"[{host}]"
    return f"https://{host}:{config.port}"
