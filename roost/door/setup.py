"""The relay setup on the Mac: ``python -m roost.door setup --host … --port … --tunnel-port …``.

It checks the values, makes up the two names the server will see (the SSH user and the systemd unit:
random and plain, so no file in the repo holds them; ``--ssh-user`` and ``--unit`` override), makes the
door's CA and its server certificate for the relay's address, makes the tunnel's SSH key if there is none
yet, writes ``relay.json``, the server's two scripts and ``~/Roost/tunnel-notes.txt``.
It never connects to the relay: the server's host key is put into the door's ``known_hosts`` by hand,
and the server's scripts are shown by ``python -m roost.door server-commands`` for the owner to read first.
"""

from __future__ import annotations

import os
import secrets
import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from roost.constants import (
    DOOR_FILE_MODE,
    DOOR_FORBIDDEN_NAME,
    DOOR_KEYGEN_TIMEOUT_S,
    DOOR_LAUNCHD_LABEL,
    DOOR_NOTES_FILE,
    DOOR_PORT,
    DOOR_PORT_MAX,
    DOOR_SETUP_PORT_MIN,
    DOOR_SSH_KEY_TYPE,
    DOOR_SSH_KEYGEN_PROGRAM,
    DOOR_SSH_USER_HEX_BYTES,
    DOOR_SSH_USER_PREFIX,
    DOOR_TUNNEL_LABEL,
    DOOR_UNIT_HEX_BYTES,
    DOOR_UNIT_WORDS,
)
from roost.door.certs import ensure_ca, issue_server_cert
from roost.door.paths import (
    DoorError,
    DoorPaths,
    RelayConfig,
    clean_host,
    ensure_root,
    host_address,
    read_relay,
    write_relay,
)
from roost.door.server_commands import run_line, write_scripts

_ROOST_DIRNAME = "Roost"
RESTART_STEPS = """Roost reads the relay's address only when it starts. Now, and after every later setup, restart both:
    make rebuild        (the gateway: until then a phone on this road can read but every change is refused)
    make door-install   (the door and the tunnel)
"""
_KEY_FAILED = "The tunnel's SSH key could not be made. Check that ssh-keygen works on this Mac and try again."


def notes_path(home: Path) -> Path:
    return home / _ROOST_DIRNAME / DOOR_NOTES_FILE


def public_key_path(paths: DoorPaths) -> Path:
    return paths.ssh_key.with_name(paths.ssh_key.name + ".pub")


def run_keygen(argv: Sequence[str]) -> None:
    """Run ``ssh-keygen`` (no shell). Tests replace this."""
    subprocess.run(list(argv), check=True, capture_output=True, timeout=DOOR_KEYGEN_TIMEOUT_S)  # noqa: S603


def _check_setup_port(port: int, what: str) -> None:
    if isinstance(port, bool) or not isinstance(port, int) or not DOOR_SETUP_PORT_MIN <= port <= DOOR_PORT_MAX:
        raise DoorError(f"The relay's {what} must be a number from {DOOR_SETUP_PORT_MIN} to {DOOR_PORT_MAX}.")


def random_unit() -> str:
    """A unit name for the server: a plain word and a few hex digits, made here and kept only in relay.json."""
    return f"{secrets.choice(DOOR_UNIT_WORDS)}-{secrets.token_hex(DOOR_UNIT_HEX_BYTES)}"


def random_ssh_user() -> str:
    return f"{DOOR_SSH_USER_PREFIX}{secrets.token_hex(DOOR_SSH_USER_HEX_BYTES)}"


def kept_names(paths: DoorPaths, host: str) -> tuple[str | None, str | None]:
    """The SSH user and unit of an earlier setup for this same server, so a second setup keeps what is there."""
    try:
        earlier = read_relay(paths)
    except (DoorError, OSError):
        return None, None
    if earlier is None or earlier.host != host:
        return None, None
    return earlier.ssh_user, earlier.unit


def checked_relay(host: str, port: int, tunnel_port: int, ssh_user: str, unit: str) -> RelayConfig:
    """The values as a RelayConfig, or a DoorError that says in a sentence what is wrong."""
    name = clean_host(host)
    if host_address(name) is None and DOOR_FORBIDDEN_NAME in name:
        raise DoorError("The relay's address can't have Roost's name in it.")
    _check_setup_port(port, "port")
    _check_setup_port(tunnel_port, "tunnel port")
    if port == tunnel_port:
        raise DoorError("The relay's port and its tunnel port must be different numbers.")
    return RelayConfig(host=name, port=port, tunnel_port=tunnel_port, ssh_user=ssh_user, unit=unit)


def ensure_ssh_key(paths: DoorPaths) -> None:
    """Make the tunnel's key pair once (no passphrase, no comment); an existing key is kept."""
    ensure_root(paths)
    if not paths.ssh_key.exists():
        argv = [DOOR_SSH_KEYGEN_PROGRAM, "-t", DOOR_SSH_KEY_TYPE, "-N", "", "-C", "", "-f", str(paths.ssh_key)]
        try:
            run_keygen(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            raise DoorError(_KEY_FAILED) from exc
    if not paths.ssh_key.is_file() or not public_key_path(paths).is_file():
        raise DoorError(_KEY_FAILED)
    os.chmod(paths.ssh_key, DOOR_FILE_MODE)


def known_hosts_steps(paths: DoorPaths, relay: RelayConfig) -> str:
    """How the owner records the server's host key by hand; the tunnel connects to nothing until it is there."""
    known_hosts = shlex.quote(str(paths.known_hosts))
    return f"""The tunnel connects only to a server whose host key is in {paths.known_hosts}.
To put it there, on this Mac:
    ssh-keyscan -t ed25519 {shlex.quote(relay.host)} > {known_hosts}
    ssh-keygen -lf {known_hosts}
and on the server:
    ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
The two fingerprints must be the same. If they differ, empty the file and do not start the tunnel.
"""


def tunnel_notes(paths: DoorPaths, relay: RelayConfig) -> str:
    """Plain words for the owner: what each name on the server and on the Mac is for, and how to remove it."""
    unit = relay.unit
    return f"""Roost phone relay: what is where, and how to remove it
(Keep this file private. It is the only place that says what the server's names mean.)

The phone reaches Roost through a small server that only passes bytes along. It cannot read them:
the encryption ends on this Mac, at Roost's door (127.0.0.1:{DOOR_PORT}).

On the server ({relay.host})
- User "{relay.ssh_user}": the account this Mac's tunnel signs in as. It has no shell and no password.
  Its one key may only listen on 127.0.0.1:{relay.tunnel_port} there.
- Port {relay.port} (public): the port the phone connects to.
- Port {relay.tunnel_port} (inner, the server's own 127.0.0.1 only): where this Mac's tunnel listens.
  Everything that arrives on port {relay.port} is passed to it.
- /etc/systemd/system/{unit}.socket: listens on port {relay.port}.
- /etc/systemd/system/{unit}.service: passes each connection to 127.0.0.1:{relay.tunnel_port}.
- A firewall rule that allows port {relay.port}.

On this Mac
- {DOOR_LAUNCHD_LABEL}: the door. It checks the phone's certificate and passes the phone to Roost.
- {DOOR_TUNNEL_LABEL}: the SSH tunnel from this Mac to the server.
- {paths.ssh_key} (and {public_key_path(paths).name}): the tunnel's key. Only the server's user "{relay.ssh_user}" accepts it.
- {paths.known_hosts}: the server's host key. The tunnel connects to no other server.
- {paths.relay}: the server's address, ports and the two names above.
- {paths.setup_script}: the script that sets the server up. Read it, then run it from this Mac:
    {run_line(relay, paths.setup_script)}
- {paths.removal_script}: the script that removes it all from the server again.

{RESTART_STEPS}
{known_hosts_steps(paths, relay)}
After this Mac sleeps or changes network, the server may keep the old tunnel's listener for a while,
so this private road can take some minutes to come back. Tailscale covers the phone meanwhile.

To remove it from the server, run the removal script ({paths.removal_script}) from this Mac.
Never paste a script into the server's shell: its history would keep every line.
    {run_line(relay, paths.removal_script)}

To remove it from this Mac:
    launchctl bootout gui/$(id -u)/{DOOR_TUNNEL_LABEL}
    launchctl bootout gui/$(id -u)/{DOOR_LAUNCHD_LABEL}
    rm -f ~/Library/LaunchAgents/{DOOR_TUNNEL_LABEL}.plist ~/Library/LaunchAgents/{DOOR_LAUNCHD_LABEL}.plist
    rm -f {paths.relay} {paths.ssh_key} {public_key_path(paths)} {paths.known_hosts}
    rm -f {paths.setup_script} {paths.removal_script}
    rm -f ~/{_ROOST_DIRNAME}/{DOOR_NOTES_FILE}
"""


def write_notes(home: Path, text: str) -> Path:
    """Write the notes (0600) whole or not at all."""
    target = notes_path(home)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, DOOR_FILE_MODE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temp, DOOR_FILE_MODE)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return target


def read_public_key(paths: DoorPaths) -> str:
    try:
        return public_key_path(paths).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DoorError("The tunnel's public key can't be read. Run the relay setup again.") from exc


def setup_relay(paths: DoorPaths, home: Path, *, host: str, port: int, tunnel_port: int,
                ssh_user: str | None = None, unit: str | None = None) -> Path:
    """Set the relay up on the Mac's side and return where the notes are. Nothing is written for bad values.

    A name that is not given is the one an earlier setup for the same server made, else a new random one.
    """
    kept_user, kept_unit = kept_names(paths, clean_host(host))
    relay = checked_relay(host, port, tunnel_port, ssh_user or kept_user or random_ssh_user(),
                          unit or kept_unit or random_unit())
    ensure_ca(paths)
    issue_server_cert(paths, relay.host)
    ensure_ssh_key(paths)
    write_scripts(paths, relay, read_public_key(paths))
    write_relay(paths, relay)
    return write_notes(home, tunnel_notes(paths, relay))
