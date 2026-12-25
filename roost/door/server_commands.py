"""The shell scripts for the relay server, for the owner to read before anyone runs them. Nothing here runs.

The relay is a plain TCP pipe: a systemd socket on the public port hands each connection to
``systemd-socket-proxyd``, which passes it to the inner port on the relay's own 127.0.0.1, where the
Mac's SSH tunnel is listening. TLS is never opened there. The tunnel's key can do one thing only:
listen on that inner port (``permitlisten``); ``permitopen`` names the same address so the forwarding
it needs can open nothing else on or behind the server.

The setup is one script that stops before its first change when the user, a unit file or a listener on
either port is already there, so it never touches something that was on the server before. The removal
is a second script of its own. Both are kept as 0600 files in the door's folder and run from the Mac with
``ssh root@<host> 'bash -s' < <file>``: nothing is pasted into the server's shell, so its history keeps
no line of them.

Nothing in the scripts says what the relay is for: no name of ours appears in them, the user and the unit
are names setup made up (``relay.json``), and the key's comment (which would name the Mac) is dropped.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from roost.constants import DOOR_SERVER_ADMIN
from roost.door.paths import DoorError, DoorPaths, RelayConfig, clean_unit, write_private

_KEY_TYPE = "ssh-ed25519"
_KEY_BODY = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")
_UNIT_DIR = "/etc/systemd/system"
_NOLOGIN = "/usr/sbin/nologin"
_PROXY = "/usr/lib/systemd/systemd-socket-proxyd"
_LOOPBACK = "127.0.0.1"
_STRICT = "set -eu"
_GONE_IS_FINE = " || true"
_NEEDED_TOOLS = ("ufw", "ss")
_REMOTE_SHELL = "bash -s"


def clean_public_key(public_key: str) -> str:
    """The key as it goes on the server: its type and body only, never its comment."""
    fields = public_key.split() if isinstance(public_key, str) else []
    if len(fields) < 2 or fields[0] != _KEY_TYPE or not _KEY_BODY.fullmatch(fields[1]):
        raise DoorError("The tunnel's public key can't be read. Run the relay setup again.")
    return f"{fields[0]} {fields[1]}"


def authorized_key_line(relay: RelayConfig, public_key: str) -> str:
    """The one ``authorized_keys`` line: the key may only listen on the inner port, and open nothing else."""
    inner = f"{_LOOPBACK}:{relay.tunnel_port}"
    return (f'restrict,port-forwarding,permitlisten="{inner}",permitopen="{inner}",command="{_NOLOGIN}" '
            f"{clean_public_key(public_key)}")


def _socket_unit(relay: RelayConfig, unit: str) -> str:
    return (f"[Unit]\nDescription={unit}\n\n"
            f"[Socket]\nListenStream=0.0.0.0:{relay.port}\n\n"
            "[Install]\nWantedBy=sockets.target\n")


def _service_unit(relay: RelayConfig, unit: str) -> str:
    return (f"[Unit]\nDescription={unit}\nRequires={unit}.socket\nAfter={unit}.socket\n\n"
            f"[Service]\nExecStart={_PROXY} {_LOOPBACK}:{relay.tunnel_port}\n"
            "DynamicUser=yes\nNoNewPrivileges=yes\nProtectSystem=strict\nProtectHome=yes\n"
            "PrivateDevices=yes\nPrivateTmp=yes\n")


def _file(path: str, body: str) -> list[str]:
    return [f"cat > {path} <<'EOF'", *body.rstrip("\n").split("\n"), "EOF"]


def _refuse(condition: str, reason: str) -> str:
    """One guard line: when the condition holds, say why on stderr and stop."""
    return f'if {condition}; then echo "{reason}" >&2; exit 1; fi'


def guard_lines(relay: RelayConfig) -> list[str]:
    """The setup's checks, all before its first change: nothing that already exists is touched."""
    unit = clean_unit(relay.unit)
    nothing = "Nothing was changed."
    files = [f"/home/{relay.ssh_user}", f"{_UNIT_DIR}/{unit}.socket", f"{_UNIT_DIR}/{unit}.service"]
    return [
        _refuse(f"id -u {relay.ssh_user} >/dev/null 2>&1", f"The user {relay.ssh_user} already exists. {nothing}"),
        *(_refuse(f"[ -e {path} ]", f"{path} already exists. {nothing}") for path in files),
        *(_refuse(f"! command -v {tool} >/dev/null 2>&1", f"This server has no {tool}. {nothing}")
          for tool in _NEEDED_TOOLS),
        _refuse(f"! [ -x {_PROXY} ]", f"{_PROXY} is not here. {nothing}"),
        *(_refuse(f'[ -n "$(ss -ltnH "sport = :{port}")" ]', f"Port {port} is already in use. {nothing}")
          for port in (relay.port, relay.tunnel_port)),
        _refuse(f'ufw status | grep -qE "^{relay.port}/tcp( |$)"',
                f"The firewall already has a rule for port {relay.port}. {nothing}"),
    ]


def setup_lines(relay: RelayConfig, public_key: str) -> list[str]:
    unit = clean_unit(relay.unit)
    user = relay.ssh_user
    home = f"/home/{user}"
    ssh_dir = f"{home}/.ssh"
    keys = f"{ssh_dir}/authorized_keys"
    return [
        _STRICT,
        *guard_lines(relay),
        f"useradd --system --create-home --home-dir {home} --shell {_NOLOGIN} {user}",
        f"install -d -m 0700 -o {user} -g {user} {ssh_dir}",
        *_file(keys, authorized_key_line(relay, public_key)),
        f"chown {user}:{user} {keys}",
        f"chmod 0600 {keys}",
        *_file(f"{_UNIT_DIR}/{unit}.socket", _socket_unit(relay, unit)),
        *_file(f"{_UNIT_DIR}/{unit}.service", _service_unit(relay, unit)),
        "systemctl daemon-reload",
        f"systemctl enable --now {unit}.socket",
        f"ufw allow {relay.port}/tcp",
    ]


def removal_lines(relay: RelayConfig) -> list[str]:
    """One line per piece the setup made, the public port closed first.

    It must be able to clean up a half-done setup: the only hard stop is a server with no such user, every
    undo step shrugs at "already gone", and the user goes last, strictly, so a failure there is seen.
    """
    unit = clean_unit(relay.unit)
    return [
        _STRICT,
        _refuse(f"! id -u {relay.ssh_user} >/dev/null 2>&1",
                f"There is no user {relay.ssh_user} here, so this is not that server. Nothing was changed."),
        f"ufw delete allow {relay.port}/tcp{_GONE_IS_FINE}",
        f"systemctl disable --now {unit}.socket{_GONE_IS_FINE}",
        f"systemctl stop {unit}.service{_GONE_IS_FINE}",
        f"rm -f {_UNIT_DIR}/{unit}.socket {_UNIT_DIR}/{unit}.service",
        "systemctl daemon-reload",
        f"pkill -KILL -u {relay.ssh_user}{_GONE_IS_FINE}",
        f"userdel --remove {relay.ssh_user}",
    ]


def setup_script(relay: RelayConfig, public_key: str) -> str:
    """The setup, whole: what ``relay-setup.sh`` holds."""
    return "\n".join(setup_lines(relay, public_key)) + "\n"


def removal_script(relay: RelayConfig) -> str:
    """The removal, whole: what ``relay-remove.sh`` holds."""
    return "\n".join(removal_lines(relay)) + "\n"


def run_line(relay: RelayConfig, script: Path) -> str:
    """The one line, typed on the Mac, that runs a kept script on the server as its admin."""
    return f"ssh {DOOR_SERVER_ADMIN}@{shlex.quote(relay.host)} {shlex.quote(_REMOTE_SHELL)} < {shlex.quote(str(script))}"


def write_scripts(paths: DoorPaths, relay: RelayConfig, public_key: str) -> None:
    """Keep both scripts in the door's folder (0600), exactly as they are shown."""
    write_private(paths, paths.setup_script, setup_script(relay, public_key).encode("utf-8"))
    write_private(paths, paths.removal_script, removal_script(relay).encode("utf-8"))


def server_commands(paths: DoorPaths, relay: RelayConfig, public_key: str) -> str:
    """What the owner reads: each script's text, where it is kept, and the line that runs it from this Mac."""
    return (
        f"# The setup script, kept in {paths.setup_script}. Read it first: it runs as {DOOR_SERVER_ADMIN} on the\n"
        "# server, and stops before any change if a name or a port is already taken.\n"
        f"{setup_script(relay, public_key)}\n"
        "# To run it, on this Mac (never paste it into the server's shell: its history would keep it):\n"
        f"{run_line(relay, paths.setup_script)}\n\n"
        f"# The removal script, kept in {paths.removal_script}. It takes away everything the setup made.\n"
        f"{removal_script(relay)}\n"
        "# To run it, on this Mac:\n"
        f"{run_line(relay, paths.removal_script)}\n"
    )
