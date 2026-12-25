"""The keeper's certificate route (docs/plans/2026-12-03-roost-vault-certificates.md C4, C5): signed, strict, two
fixed ``docker exec -i`` argvs (uid 10002 for the NSS database, root for the policy) with every secret on stdin,
and an audit line with only the verb and the number of sites. Security review (2026-12-03): an install first
stops and starts the computer through its manager (a fresh tmpfs, none of the bot's processes), and a removal
stops it (the tmpfs, with the database, any copy and the policy, is gone); a paused computer is handled the same.

Over TestClient with a fake docker runner and a fake certificate runner: nothing here starts Docker."""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from roost.config import RoostConfig
from roost.constants import CERT_KEEPER_TIMEOUT_S, VAULT_CERT_SITES_MAX
from roost.desk.signing import signed_headers
from roost.keeper.app import create_app
from roost.keeper.computer_certs import CertBody, build_cert_argv
from roost.keeper.computer_room import ComputerRoom
from roost.keeper.computers import ComputerManager
from roost.keeper.workspaces import _RunOutcome

_SECRET = "k" * 32
BOT = str(uuid.uuid4())
PASSWORD = "one-time-Secret-Value-123"
P12_B64 = base64.b64encode(b"\x30\x82fake-p12").decode()
CONTAINER = f"roost-computer-{BOT}"


class DockerFake:
    """Logs each container call's docker verb (``stop``, ``start``, ``pause``…) to the shared log; ``fail`` makes
    a verb exit 1."""

    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.fail: frozenset[str] = frozenset()

    async def __call__(self, argv, timeout_s) -> _RunOutcome:
        argv = list(argv)
        if argv[1] in ("run", "start", "stop", "pause", "unpause"):
            self.log.append(argv[1])
            if argv[1] in self.fail:
                return _RunOutcome(1, b"", b"docker failed\n", False)
        if argv[1] == "info":
            return _RunOutcome(0, f"{8000 * 1024 * 1024}\n".encode(), b"", False)
        if argv[1] == "stats":
            return _RunOutcome(0, b"2000MiB / 8GiB\n", b"", False)
        return _RunOutcome(0, b"", b"", False)


class FakeNetworks:
    async def ensure_egress(self) -> None: ...
    async def ensure_bot_network(self, bot_id: str) -> None: ...
    async def remove_bot_network(self, bot_id: str) -> None: ...


class CertFake:
    """Records (argv, stdin, timeout); ``codes`` maps a roost-cert verb to its exit code."""

    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.calls: list[tuple[list[str], bytes, float]] = []
        self.codes: dict[str, int] = {}
        self.raises = False

    async def __call__(self, argv, stdin, timeout_s) -> _RunOutcome:
        self.calls.append((list(argv), stdin, timeout_s))
        self.log.append(f"cert:{argv[-1]}")
        if self.raises:
            raise OSError("docker missing")
        code = self.codes.get(argv[-1], 0)
        return _RunOutcome(code, b"", b"failed\n" if code else b"", False)

    def verbs(self) -> list[str]:
        return [argv[-1] for argv, _, _ in self.calls]


@pytest.fixture
def config(tmp_path: Path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "data", desks_dir=tmp_path / "desks",
                       keeper_secret=_SECRET)


@pytest.fixture
def log() -> list[str]:
    return []


@pytest.fixture
def cert(log) -> CertFake:
    return CertFake(log)


@pytest.fixture
def docker(log) -> DockerFake:
    return DockerFake(log)


@pytest.fixture
def client(config, cert, docker) -> TestClient:
    app = create_app(config)
    app.state.computers = ComputerManager(config, FakeNetworks(), runner=docker)
    app.state.room = ComputerRoom(app.state.computers, runner=docker)
    app.state.cert_runner = cert
    return TestClient(app)


def _post(client: TestClient, path: str, payload: dict | bytes, *, sign: bool = True):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    headers = signed_headers(_SECRET, "POST", path, body) if sign else {}
    return client.post(path, headers=headers, content=body)


def _install_body(**over) -> dict:
    return {"verb": "install", "p12_b64": P12_B64, "password": PASSWORD, "patterns": ["gob.es", "seg-social.es"],
            "issuer_cn": "AC FNMT Usuarios", "subject_cn": "GARCIA LOPEZ JUAN", **over}


def _cert(client, payload, *, bot_id=BOT, sign=True):
    return _post(client, f"/desks/{bot_id}/computer/certificate", payload, sign=sign)


def _start(client, bot_id=BOT):
    return _post(client, f"/desks/{bot_id}/computer/start", {"busy": []})


def _audit_text(config) -> str:
    path = config.database_dir / "keeper-audit.log"
    return path.read_text() if path.exists() else ""


def _audit(config) -> list[dict]:
    return [json.loads(line) for line in _audit_text(config).splitlines()]


def test_unsigned_is_refused(client, cert):
    _start(client)
    assert _cert(client, _install_body(), sign=False).status_code == 401
    assert cert.calls == []


def test_a_bad_bot_id_is_400(client, cert):
    assert _cert(client, _install_body(), bot_id="nope").status_code == 400
    assert cert.calls == []


@pytest.mark.parametrize("body", [
    {"verb": "purge"}, _install_body(extra=1), _install_body(password=None), _install_body(patterns=[]),
    _install_body(patterns=["es"]), _install_body(patterns=["gob.es/x"]), _install_body(patterns="gob.es"),
    _install_body(patterns=[f"s{i}.es" for i in range(VAULT_CERT_SITES_MAX + 1)]),
    _install_body(issuer_cn=""), _install_body(subject_cn=None), _install_body(p12_b64=""),
    _install_body(password="x" * 257), {"verb": "remove", "password": PASSWORD},
])
def test_a_bad_body_is_422_and_never_echoes_the_password(client, cert, body):
    _start(client)
    response = _cert(client, body)
    assert response.status_code == 422
    assert PASSWORD not in response.text and P12_B64 not in response.text
    assert cert.calls == []


def _state(client) -> str:
    return client.app.state.computers.state(BOT)


def _pause(client) -> None:
    assert _post(client, f"/desks/{BOT}/computer/pause", {}).status_code == 200
    assert _state(client) == "paused"


def test_an_install_never_wakes_a_stopped_or_absent_computer(client, cert, config, log):
    response = _cert(client, _install_body())
    assert (response.status_code, response.json()["detail"]) == (409, "asleep")
    _start(client)
    assert _post(client, f"/desks/{BOT}/computer/stop", {}).status_code == 200
    log.clear()
    assert _cert(client, _install_body()).status_code == 409
    assert cert.calls == [] and log == []
    assert _audit(config)[-1]["result"] == "asleep"


def test_install_runs_on_a_freshly_started_computer_with_the_secrets_on_stdin_only(client, cert, config, log):
    _start(client)
    log.clear()
    response = _cert(client, _install_body())
    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert log == ["stop", "start", "cert:nss-install", "cert:policy-set"]     # a fresh tmpfs first
    assert _state(client) == "running"
    (nss_argv, nss_in, nss_t), (pol_argv, pol_in, pol_t) = cert.calls
    assert nss_argv == ["docker", "exec", "-i", "--user", "10002:10002", "-e", "HOME=/home/comp", CONTAINER,
                        "/usr/local/bin/roost-cert", "nss-install"]
    assert pol_argv == ["docker", "exec", "-i", "--user", "0:0", CONTAINER, "/usr/local/bin/roost-cert",
                        "policy-set"]
    assert json.loads(nss_in) == {"p12_b64": P12_B64, "password": PASSWORD}
    assert json.loads(pol_in) == {"patterns": ["gob.es", "seg-social.es"], "issuer_cn": "AC FNMT Usuarios",
                                  "subject_cn": "GARCIA LOPEZ JUAN"}
    assert nss_t == pol_t == CERT_KEEPER_TIMEOUT_S
    for argv, _, _ in cert.calls:
        assert PASSWORD not in " ".join(argv) and P12_B64 not in " ".join(argv)
    entry = _audit(config)[-1]
    assert (entry["action"], entry["verb"], entry["result"], entry["size"]) == ("computer_certificate", "install",
                                                                               "ok", 2)
    text = _audit_text(config)
    for secret in (PASSWORD, P12_B64, "gob.es", "GARCIA"):
        assert secret not in text


def test_a_paused_computer_is_stopped_and_started_fresh_too(client, cert, log):
    _start(client)
    _pause(client)
    log.clear()
    assert _cert(client, _install_body()).status_code == 200
    assert log == ["stop", "start", "cert:nss-install", "cert:policy-set"]
    assert _state(client) == "running"


def test_a_computer_that_will_not_restart_gets_nothing(client, cert, docker, log):
    _start(client)
    docker.fail = frozenset({"start"})
    assert _cert(client, _install_body()).status_code == 500
    assert cert.calls == [] and _state(client) == "stopped"
    docker.fail = frozenset()
    _start(client)
    docker.fail = frozenset({"stop"})
    assert _cert(client, _install_body()).status_code == 500
    assert cert.calls == []


def test_a_failed_import_is_500_never_sets_the_policy_and_wipes_the_computer(client, cert, config, log):
    _start(client)
    cert.codes = {"nss-install": 4}
    log.clear()
    response = _cert(client, _install_body())
    assert (response.status_code, response.json()["detail"]) == (500, "certificate failed")
    assert log == ["stop", "start", "cert:nss-install", "stop"]
    assert _state(client) == "stopped"
    assert _audit(config)[-1]["result"] == "error"


def test_a_failed_policy_clears_the_database_and_wipes_the_computer(client, cert, log):
    _start(client)
    cert.codes = {"policy-set": 4}
    log.clear()
    assert _cert(client, _install_body()).status_code == 500
    assert log == ["stop", "start", "cert:nss-install", "cert:policy-set", "cert:nss-clear", "stop"]
    assert _state(client) == "stopped"


def test_remove_clears_then_stops_the_computer(client, cert, config, log):
    _start(client)
    log.clear()
    response = _cert(client, {"verb": "remove"})
    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert log == ["cert:nss-clear", "cert:policy-clear", "stop"]
    assert _state(client) == "stopped"
    (nss_argv, nss_in, _), (pol_argv, pol_in, _) = cert.calls
    assert "10002:10002" in nss_argv and "0:0" in pol_argv
    assert nss_in == pol_in == b""
    entry = _audit(config)[-1]
    assert (entry["verb"], entry["result"], entry["size"]) == ("remove", "ok", 0)


def test_remove_ignores_failed_clears_because_the_stop_is_what_counts(client, cert, log):
    _start(client)
    cert.codes = {"nss-clear": 4, "policy-clear": 4}
    log.clear()
    assert _cert(client, {"verb": "remove"}).status_code == 200
    assert log == ["cert:nss-clear", "cert:policy-clear", "stop"]
    cert.raises = True
    _start(client)
    assert _cert(client, {"verb": "remove"}).status_code == 200
    assert _state(client) == "stopped"


def test_remove_stops_a_paused_computer_without_an_exec(client, cert, log):
    _start(client)
    _pause(client)
    log.clear()
    assert _cert(client, {"verb": "remove"}).status_code == 200
    assert log == ["stop"] and _state(client) == "stopped"


def test_remove_on_a_stopped_or_absent_computer_has_nothing_to_do(client, cert, log):
    assert _cert(client, {"verb": "remove"}).status_code == 200
    _start(client)
    _post(client, f"/desks/{BOT}/computer/stop", {})
    log.clear()
    assert _cert(client, {"verb": "remove"}).status_code == 200
    assert log == [] and cert.calls == []


def test_a_stop_that_fails_is_500_so_the_gateway_keeps_its_row(client, cert, docker, config):
    _start(client)
    docker.fail = frozenset({"stop"})
    response = _cert(client, {"verb": "remove"})
    assert (response.status_code, response.json()["detail"]) == (500, "certificate failed")
    assert _audit(config)[-1]["result"] == "error"


def test_the_body_never_shows_its_secrets_in_repr():
    body = CertBody.model_validate(_install_body())
    assert PASSWORD not in repr(body) and P12_B64 not in repr(body)


def test_build_argv_refuses_a_bad_id_and_an_unknown_verb():
    with pytest.raises(ValueError):
        build_cert_argv("nope", "nss-clear")
    with pytest.raises(ValueError):
        build_cert_argv(BOT, "rm -rf")
