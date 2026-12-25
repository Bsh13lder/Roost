"""The relay setup, the door's and the tunnel's launchd agents, and the lines for the relay server."""

from __future__ import annotations

import json
import plistlib
import re
import subprocess
from pathlib import Path

import pytest
from cryptography import x509

from roost.constants import DOOR_PORT
from roost.door.paths import DoorError, DoorPaths, RelayConfig, door_paths, read_relay, write_relay
from roost.door import __main__ as door_main
from roost.door import setup as door_setup
from roost.door.launchd import (
    DOOR_LABEL,
    TUNNEL_LABEL,
    render_door_plist,
    render_tunnel_plist,
    venv_python,
)
from roost.door.server_commands import removal_script, run_line, server_commands, setup_script, write_scripts
from roost.door.setup import known_hosts_steps, notes_path, setup_relay, tunnel_notes

RELAY_NAME = "relay.example.net"
RELAY_IP = "203.0.113.7"
PORT = 40443
TUNNEL_PORT = 40022
SSH_USER = "edge"
PUBLIC_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeFakeFakeFakeFakeFakeFakeFakeFakeFakeFake"
UNIT = "netfwd-3fa1"
REMOVE_UNIT_FILES = f"rm -f /etc/systemd/system/{UNIT}.socket /etc/systemd/system/{UNIT}.service"
RELAY = RelayConfig(host=RELAY_IP, port=PORT, tunnel_port=TUNNEL_PORT, ssh_user=SSH_USER, unit=UNIT)
RESTART = "make rebuild"


def _home(tmp_path: Path) -> Path:
    return tmp_path / "home"


def _paths(tmp_path: Path) -> DoorPaths:
    return door_paths(_home(tmp_path) / "Roost" / "data")


def _mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


@pytest.fixture
def keygen(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """A fake ``ssh-keygen``: it records its arguments and writes the two key files."""
    calls: list[list[str]] = []

    def fake(argv: list[str]) -> None:
        calls.append(list(argv))
        key = Path(argv[argv.index("-f") + 1])
        key.write_text("PRIVATE\n", encoding="utf-8")
        key.chmod(0o644)  # setup must tighten it
        key.with_name(key.name + ".pub").write_text(PUBLIC_KEY + " someone@a-mac.local\n", encoding="utf-8")

    monkeypatch.setattr(door_setup, "run_keygen", fake)
    return calls


def _setup(tmp_path: Path, **changes: object) -> None:
    values: dict[str, object] = {"host": RELAY_NAME, "port": PORT, "tunnel_port": TUNNEL_PORT, "ssh_user": SSH_USER,
                                 "unit": UNIT}
    values.update(changes)
    setup_relay(_paths(tmp_path), _home(tmp_path), **values)  # type: ignore[arg-type]


# --- setup -------------------------------------------------------------------------------------


def test_setup_validates_and_writes_relay_json_and_notes(tmp_path: Path, keygen: list[list[str]]) -> None:
    paths = _paths(tmp_path)
    _setup(tmp_path, host=" Relay.Example.NET ")

    named = RelayConfig(host=RELAY_NAME, port=PORT, tunnel_port=TUNNEL_PORT, ssh_user=SSH_USER, unit=UNIT)
    assert read_relay(paths) == named
    assert _mode(paths.root) == 0o700
    assert _mode(paths.relay) == 0o600
    assert paths.ca_cert.exists() and paths.ca_key.exists()
    san = x509.load_pem_x509_certificate(paths.server_cert.read_bytes()).extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == [RELAY_NAME]

    assert keygen == [["/usr/bin/ssh-keygen", "-t", "ed25519", "-N", "", "-C", "", "-f", str(paths.ssh_key)]]
    assert _mode(paths.ssh_key) == 0o600

    notes = notes_path(_home(tmp_path))
    assert notes == _home(tmp_path) / "Roost" / "tunnel-notes.txt"
    assert _mode(notes) == 0o600
    text = notes.read_text(encoding="utf-8")
    for word in (RELAY_NAME, str(PORT), str(TUNNEL_PORT), SSH_USER, f"{UNIT}.socket", f"{UNIT}.service",
                 DOOR_LABEL, TUNNEL_LABEL, str(paths.ssh_key), "launchctl bootout",
                 str(paths.setup_script), str(paths.removal_script), run_line(named, paths.setup_script),
                 run_line(named, paths.removal_script), "history", RESTART, "make door-install",
                 f"ssh-keyscan -t ed25519 {RELAY_NAME} > {paths.known_hosts}", f"ssh-keygen -lf {paths.known_hosts}",
                 "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub", "sleeps or changes network",
                 "some minutes", "Tailscale"):
        assert word in text, word


def test_setup_keeps_an_ssh_key_it_already_made(tmp_path: Path, keygen: list[list[str]]) -> None:
    _setup(tmp_path)
    ca_before = _paths(tmp_path).ca_cert.read_bytes()
    _setup(tmp_path, host=RELAY_IP)

    assert len(keygen) == 1
    assert _paths(tmp_path).ca_cert.read_bytes() == ca_before
    relay = read_relay(_paths(tmp_path))
    assert relay is not None and relay.host == RELAY_IP


def test_setup_says_so_when_ssh_keygen_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(argv: list[str]) -> None:
        raise OSError("no such file")

    monkeypatch.setattr(door_setup, "run_keygen", broken)
    with pytest.raises(DoorError, match="SSH key"):
        _setup(tmp_path)

    monkeypatch.setattr(door_setup, "run_keygen", lambda argv: None)  # ran, but left no key behind
    with pytest.raises(DoorError, match="SSH key"):
        _setup(tmp_path)


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        ({"host": "not a host!"}, "address"),
        ({"host": ""}, "address"),
        ({"host": "roost.example.net"}, "Roost's name"),
        ({"port": 443}, "1024"),
        ({"port": 70000}, "65535"),
        ({"tunnel_port": 22}, "1024"),
        ({"tunnel_port": PORT}, "different"),
        ({"ssh_user": "Root User"}, "user name"),
        ({"ssh_user": "x" * 33}, "user name"),
        ({"ssh_user": "9lives"}, "user name"),
        ({"ssh_user": "roostfwd"}, "Roost's name"),
        ({"ssh_user": "my_roost"}, "Roost's name"),
        ({"unit": "roost-fwd"}, "unit name"),
        ({"unit": "bad name; rm -rf /"}, "unit name"),
        ({"unit": "x" * 33}, "unit name"),
    ],
)
def test_bad_setup_values_are_refused_with_a_sentence(
    tmp_path: Path, keygen: list[list[str]], changes: dict[str, object], sentence: str,
) -> None:
    with pytest.raises(DoorError) as refused:
        _setup(tmp_path, **changes)

    assert sentence in str(refused.value)
    assert str(refused.value).endswith(".")
    assert keygen == []
    assert not _paths(tmp_path).relay.exists()
    assert not notes_path(_home(tmp_path)).exists()
    assert not _paths(tmp_path).setup_script.exists() and not _paths(tmp_path).removal_script.exists()


def test_setup_makes_up_the_servers_names_when_none_are_given(tmp_path: Path, keygen: list[list[str]]) -> None:
    paths = _paths(tmp_path)
    seen: set[tuple[str, str]] = set()
    for host in ("a.example.net", "b.example.net", "c.example.net"):
        setup_relay(paths, _home(tmp_path), host=host, port=PORT, tunnel_port=TUNNEL_PORT)
        relay = read_relay(paths)
        assert relay is not None
        assert re.fullmatch(r"(netfwd|tcpfwd|sockrelay|portfwd)-[0-9a-f]{4}", relay.unit), relay.unit
        assert re.fullmatch(r"svc[0-9a-f]{6}", relay.ssh_user), relay.ssh_user
        seen.add((relay.ssh_user, relay.unit))
        script = paths.setup_script.read_text(encoding="utf-8")
        assert f"Description={relay.unit}\n" in script and f"--shell /usr/sbin/nologin {relay.ssh_user}\n" in script
    assert len(seen) == 3  # a new server gets new names

    stored = json.loads(paths.relay.read_text(encoding="utf-8"))
    assert set(stored) == {"host", "port", "tunnel_port", "ssh_user", "unit"}


def test_a_second_setup_for_the_same_server_keeps_its_names(tmp_path: Path, keygen: list[list[str]]) -> None:
    paths = _paths(tmp_path)
    setup_relay(paths, _home(tmp_path), host=RELAY_IP, port=PORT, tunnel_port=TUNNEL_PORT)
    first = read_relay(paths)
    setup_relay(paths, _home(tmp_path), host=RELAY_IP, port=PORT + 1, tunnel_port=TUNNEL_PORT)
    second = read_relay(paths)
    assert first is not None and second is not None
    assert (second.ssh_user, second.unit, second.port) == (first.ssh_user, first.unit, PORT + 1)

    setup_relay(paths, _home(tmp_path), host=RELAY_IP, port=PORT, tunnel_port=TUNNEL_PORT, ssh_user="edge", unit="fwd-1")
    third = read_relay(paths)
    assert third is not None and (third.ssh_user, third.unit) == ("edge", "fwd-1")


def test_setup_keeps_both_server_scripts_private(tmp_path: Path, keygen: list[list[str]]) -> None:
    paths = _paths(tmp_path)
    _setup(tmp_path, host=RELAY_IP)

    assert _mode(paths.setup_script) == 0o600 and _mode(paths.removal_script) == 0o600
    assert paths.setup_script.read_text(encoding="utf-8") == setup_script(RELAY, PUBLIC_KEY)
    assert paths.removal_script.read_text(encoding="utf-8") == removal_script(RELAY)
    assert sorted(p.name for p in paths.root.iterdir() if p.name.startswith(".")) == []


# --- the launchd agents ------------------------------------------------------------------------


def test_the_tunnel_plist_has_exactly_the_ssh_args(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    plist = plistlib.loads(render_tunnel_plist(paths, RELAY))

    assert plist["Label"] == "app.roost.tunnel"
    assert plist["ProgramArguments"] == [
        "/usr/bin/ssh", "-N", "-T",
        "-F", "none",
        "-i", str(paths.ssh_key),
        "-o", "IdentitiesOnly=yes",
        "-o", "ExitOnForwardFailure=yes",
        "-o", "ServerAliveInterval=30",
        "-o", "ServerAliveCountMax=3",
        "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={paths.known_hosts}",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-R", f"127.0.0.1:{TUNNEL_PORT}:127.0.0.1:{DOOR_PORT}",
        f"{SSH_USER}@{RELAY_IP}",
    ]
    assert plist["KeepAlive"] is True
    assert plist["RunAtLoad"] is True
    assert plist["ThrottleInterval"] == 30
    log = str(_home(tmp_path) / "Roost" / "logs" / "tunnel.log")
    assert plist["StandardOutPath"] == log and plist["StandardErrorPath"] == log


def test_the_door_plist_runs_serve_from_the_venv(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    python = venv_python(_home(tmp_path))
    plist = plistlib.loads(render_door_plist(paths, python))

    assert python == _home(tmp_path) / "Roost" / "venv" / "bin" / "python"
    assert plist["Label"] == "app.roost.door"
    assert plist["ProgramArguments"] == [str(python), "-m", "roost.door", "serve"]
    assert plist["RunAtLoad"] is True and plist["KeepAlive"] is True
    assert plist["EnvironmentVariables"] == {"ROOST_DATA_DIR": str(paths.root.parent)}
    log = str(_home(tmp_path) / "Roost" / "logs" / "door.log")
    assert plist["StandardOutPath"] == log and plist["StandardErrorPath"] == log


def test_an_agent_under_desktop_or_a_relative_path_is_refused(tmp_path: Path) -> None:
    desktop = door_paths(tmp_path / "Desktop" / "Roost" / "data")
    with pytest.raises(DoorError, match="Desktop"):
        render_tunnel_plist(desktop, RELAY)
    with pytest.raises(DoorError, match="Desktop"):
        render_door_plist(_paths(tmp_path), tmp_path / "Desktop" / "venv" / "bin" / "python")
    with pytest.raises(DoorError, match="absolute"):
        render_door_plist(_paths(tmp_path), Path("venv/bin/python"))
    with pytest.raises(DoorError, match="absolute"):
        render_tunnel_plist(door_paths(Path("data")), RELAY)


# --- the scripts for the relay server ----------------------------------------------------------


def test_the_server_scripts_are_incognito() -> None:
    text = setup_script(RELAY, PUBLIC_KEY + " someone@roost-mac.local\n")
    removal = removal_script(RELAY)

    assert "roost" not in (text + removal).lower()
    assert "someone@" not in text
    assert (f"useradd --system --create-home --home-dir /home/{SSH_USER} --shell /usr/sbin/nologin {SSH_USER}\n"
            in text)
    assert (f'restrict,port-forwarding,permitlisten="127.0.0.1:{TUNNEL_PORT}",'
            f'permitopen="127.0.0.1:{TUNNEL_PORT}",command="/usr/sbin/nologin" {PUBLIC_KEY}\n') in text
    assert text.count("permitlisten") == 1 and text.count(f'permitlisten="127.0.0.1:{TUNNEL_PORT}"') == 1
    assert text.count("permitopen") == 1 and text.count(f'permitopen="127.0.0.1:{TUNNEL_PORT}"') == 1
    assert f"install -d -m 0700 -o {SSH_USER} -g {SSH_USER} /home/{SSH_USER}/.ssh" in text
    assert f"chmod 0600 /home/{SSH_USER}/.ssh/authorized_keys" in text
    assert f"chown {SSH_USER}:{SSH_USER} /home/{SSH_USER}/.ssh/authorized_keys" in text
    assert f"ListenStream=0.0.0.0:{PORT}\n" in text
    assert f"systemd-socket-proxyd 127.0.0.1:{TUNNEL_PORT}\n" in text
    for line in ("DynamicUser=yes", "NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes",
                 "PrivateDevices=yes", "PrivateTmp=yes"):
        assert line + "\n" in text
    assert text.count(f"Description={UNIT}\n") == 2 and text.count("Description=") == 2
    assert f"systemctl enable --now {UNIT}.socket\n" in text
    assert f"ufw allow {PORT}/tcp\n" in text
    assert "comment" not in text
    assert "useradd" in text and "userdel" not in text
    assert "bash -s" not in text + removal  # a script, never a block to paste


def test_no_file_in_the_package_holds_a_name_the_server_will_see() -> None:
    """The unit and the user are made per install: the scripts' names come only from relay.json."""
    other = RelayConfig(host=RELAY_IP, port=PORT, tunnel_port=TUNNEL_PORT, ssh_user="svc0a1b2c", unit="portfwd-77aa")
    text = setup_script(other, PUBLIC_KEY) + removal_script(other)

    assert UNIT not in text and SSH_USER not in text.replace("/etc/systemd", "")
    assert text.count("portfwd-77aa") >= 10 and "svc0a1b2c" in text
    from roost import constants

    assert not hasattr(constants, "DOOR_RELAY_UNIT")


def test_the_setup_script_refuses_before_it_changes_anything() -> None:
    setup = setup_script(RELAY, PUBLIC_KEY).rstrip("\n").split("\n")
    assert setup[0] == "set -eu"

    guards = [
        f"if id -u {SSH_USER} >/dev/null 2>&1; then",
        f"if [ -e /etc/systemd/system/{UNIT}.socket ]; then",
        f"if [ -e /etc/systemd/system/{UNIT}.service ]; then",
        f"if [ -e /home/{SSH_USER} ]; then",
        "if ! command -v ufw >/dev/null 2>&1; then",
        "if ! command -v ss >/dev/null 2>&1; then",
        "if ! [ -x /usr/lib/systemd/systemd-socket-proxyd ]; then",
        f'if [ -n "$(ss -ltnH "sport = :{PORT}")" ]; then',
        f'if [ -n "$(ss -ltnH "sport = :{TUNNEL_PORT}")" ]; then',
        f'if ufw status | grep -qE "^{PORT}/tcp( |$)"; then',
    ]
    where = {guard: next((i for i, line in enumerate(setup) if line.startswith(guard)), -1) for guard in guards}
    assert where[guards[5]] < where[guards[7]]  # ss is known to be there before it is asked
    assert where[guards[4]] < where[guards[9]]  # and so is ufw
    first_change = next(i for i, line in enumerate(setup) if line.startswith("useradd "))
    for guard in guards:
        at = next((i for i, line in enumerate(setup) if line.startswith(guard)), None)
        assert at is not None, guard
        assert at < first_change, guard
        assert setup[at].endswith(">&2; exit 1; fi"), guard
        assert "echo " in setup[at]
    changers = ("useradd", "install ", "cat >", "chown", "chmod", "systemctl", "ufw")
    assert not any(line.startswith(changers) for line in setup[1:first_change])


def test_the_removal_is_its_own_script_and_wants_the_user_to_exist() -> None:
    removal = removal_script(RELAY).rstrip("\n").split("\n")
    assert removal[0] == "set -eu"
    assert removal[1].startswith(f"if ! id -u {SSH_USER} >/dev/null 2>&1; then")
    assert removal[1].endswith(">&2; exit 1; fi")
    assert removal[2:] == [
        f"ufw delete allow {PORT}/tcp || true",
        f"systemctl disable --now {UNIT}.socket || true",
        f"systemctl stop {UNIT}.service || true",
        REMOVE_UNIT_FILES,
        "systemctl daemon-reload",
        f"pkill -KILL -u {SSH_USER} || true",
        f"userdel --remove {SSH_USER}",
    ]
    hard_stops = [line for line in removal if "exit 1" in line]
    assert hard_stops == [removal[1]]


def test_the_notes_point_to_the_removal_file_and_never_show_a_block_to_paste(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    notes = tunnel_notes(paths, RELAY)

    assert f"    {run_line(RELAY, paths.removal_script)}\n" in notes
    assert f"({paths.removal_script})" in notes
    assert "set -eu" not in notes and "userdel" not in notes and "<<" not in notes
    assert f"rm -f {paths.setup_script} {paths.removal_script}\n" in notes
    assert "after every later setup" in notes


def test_the_run_line_feeds_the_kept_file_to_the_servers_shell() -> None:
    plain = door_paths(Path("/Users/me/Roost/data"))
    spaced = door_paths(Path("/Users/a b/Roost/data"))

    assert run_line(RELAY, plain.setup_script) == (
        f"ssh root@{RELAY_IP} 'bash -s' < /Users/me/Roost/data/door/relay-setup.sh")
    assert run_line(RELAY, spaced.removal_script) == (
        f"ssh root@{RELAY_IP} 'bash -s' < '/Users/a b/Roost/data/door/relay-remove.sh'")
    for line in (run_line(RELAY, plain.setup_script), run_line(RELAY, spaced.removal_script)):
        checked = subprocess.run(["/bin/bash", "-n"], input=line + "\n", capture_output=True, text=True, check=False)
        assert checked.returncode == 0, checked.stderr


def test_the_script_files_are_private_and_hold_exactly_what_is_shown(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    write_scripts(paths, RELAY, PUBLIC_KEY + " someone@a-mac.local\n")
    shown = server_commands(paths, RELAY, PUBLIC_KEY)

    for kept in (paths.setup_script, paths.removal_script):
        assert _mode(kept) == 0o600
        assert kept.read_text(encoding="utf-8") in shown
        assert f"\n{run_line(RELAY, kept)}\n" in shown
    assert paths.setup_script.read_text(encoding="utf-8") == setup_script(RELAY, PUBLIC_KEY)
    assert paths.removal_script.read_text(encoding="utf-8") == removal_script(RELAY)
    assert shown.index(str(paths.setup_script)) < shown.index("useradd") < shown.index(str(paths.removal_script))
    assert "paste" in shown and "history" in shown


def test_the_known_hosts_steps_quote_their_paths() -> None:
    paths = door_paths(Path("/Users/a b/Roost/data"))
    steps = known_hosts_steps(paths, RELAY)

    assert f"ssh-keyscan -t ed25519 {RELAY_IP} > '/Users/a b/Roost/data/door/known_hosts'\n" in steps
    assert "ssh-keygen -lf '/Users/a b/Roost/data/door/known_hosts'\n" in steps
    checked = subprocess.run(["/bin/bash", "-n"], input=steps.split("To put it there, on this Mac:\n")[1].split(
        "and on the server")[0], capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stderr


def test_the_scripts_and_what_is_shown_are_valid_shell(tmp_path: Path) -> None:
    """Syntax only (``bash -n`` runs nothing): each script, then the whole shown text (its notes are comments)."""
    for script in (setup_script(RELAY, PUBLIC_KEY), removal_script(RELAY),
                   server_commands(_paths(tmp_path), RELAY, PUBLIC_KEY)):
        checked = subprocess.run(["/bin/bash", "-n"], input=script, capture_output=True, text=True, check=False)
        assert checked.returncode == 0, checked.stderr


def test_a_bad_public_key_is_refused() -> None:
    for bad in ("", "ssh-rsa AAAA", 'ssh-ed25519 AAAA"; reboot', "ssh-ed25519"):
        with pytest.raises(DoorError, match="public key"):
            setup_script(RELAY, bad)


# --- the command line --------------------------------------------------------------------------


def _cli(tmp_path: Path, *args: str) -> int:
    return door_main.main([*args, "--home", str(_home(tmp_path)), "--data-dir", str(_paths(tmp_path).root.parent)])


def _setup_cli(tmp_path: Path, *, port: str = str(PORT)) -> int:
    return _cli(tmp_path, "setup", "--host", RELAY_IP, "--port", port, "--tunnel-port", str(TUNNEL_PORT),
                "--ssh-user", SSH_USER, "--unit", UNIT)


def test_the_command_line_sets_up_writes_both_plists_and_prints_the_commands(
    tmp_path: Path, keygen: list[list[str]], capsys: pytest.CaptureFixture[str],
) -> None:
    assert _setup_cli(tmp_path) == 0
    assert read_relay(_paths(tmp_path)) == RELAY
    out = capsys.readouterr().out
    assert str(notes_path(_home(tmp_path))) in out
    known_hosts = _paths(tmp_path).known_hosts
    assert f"ssh-keyscan -t ed25519 {RELAY_IP} > {known_hosts}" in out
    assert f"ssh-keygen -lf {known_hosts}" in out
    assert "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub" in out
    assert RESTART in out and "make door-install" in out and "restart" in out

    agents = tmp_path / "LaunchAgents"
    assert _cli(tmp_path, "launchd", "write-door", str(agents / "door.plist")) == 0
    assert _cli(tmp_path, "launchd", "write-tunnel", str(agents / "tunnel.plist")) == 0
    door = plistlib.loads((agents / "door.plist").read_bytes())
    tunnel = plistlib.loads((agents / "tunnel.plist").read_bytes())
    assert door["ProgramArguments"][0] == str(venv_python(_home(tmp_path)))
    assert tunnel["ProgramArguments"][-1] == f"{SSH_USER}@{RELAY_IP}"
    assert _mode(agents / "door.plist") == 0o644 and _mode(agents / "tunnel.plist") == 0o644
    assert sorted(p.name for p in agents.iterdir()) == ["door.plist", "tunnel.plist"]
    capsys.readouterr()

    assert _cli(tmp_path, "server-commands") == 0
    printed = capsys.readouterr().out
    paths = _paths(tmp_path)
    assert printed == server_commands(paths, RELAY, PUBLIC_KEY)
    assert f"ssh root@{RELAY_IP} 'bash -s' < {paths.setup_script}\n" in printed
    assert f"ssh root@{RELAY_IP} 'bash -s' < {paths.removal_script}\n" in printed
    assert paths.setup_script.read_text(encoding="utf-8") == setup_script(RELAY, PUBLIC_KEY)
    assert _mode(paths.setup_script) == 0o600 and _mode(paths.removal_script) == 0o600


def test_the_command_line_needs_no_names_and_shows_scripts_it_wrote_again(
    tmp_path: Path, keygen: list[list[str]], capsys: pytest.CaptureFixture[str],
) -> None:
    assert _cli(tmp_path, "setup", "--host", RELAY_IP, "--port", str(PORT), "--tunnel-port", str(TUNNEL_PORT)) == 0
    paths = _paths(tmp_path)
    relay = read_relay(paths)
    assert relay is not None and relay.unit != UNIT and relay.ssh_user.startswith("svc")
    paths.setup_script.unlink()
    paths.removal_script.unlink()
    capsys.readouterr()

    assert _cli(tmp_path, "server-commands") == 0
    printed = capsys.readouterr().out
    assert paths.setup_script.read_text(encoding="utf-8") in printed
    assert paths.removal_script.read_text(encoding="utf-8") == removal_script(relay)


def test_the_command_line_refuses_in_plain_words(
    tmp_path: Path, keygen: list[list[str]], capsys: pytest.CaptureFixture[str],
) -> None:
    assert _setup_cli(tmp_path, port="80") == 1
    assert "1024" in capsys.readouterr().err

    target = tmp_path / "LaunchAgents" / "tunnel.plist"
    assert _cli(tmp_path, "launchd", "write-tunnel", str(target)) == 1
    assert "not set up" in capsys.readouterr().err
    assert not target.exists()

    assert _cli(tmp_path, "server-commands") == 1
    assert "not set up" in capsys.readouterr().err

    write_relay(_paths(tmp_path), RELAY)  # set up, but the key's public half is gone
    assert _cli(tmp_path, "server-commands") == 1
    assert "public key" in capsys.readouterr().err
