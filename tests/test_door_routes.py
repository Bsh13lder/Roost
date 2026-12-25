"""The gateway's door routes: add and remove phones (docs/plans/2026-12-11-roost-phone-relay.md, Task 3)."""

from __future__ import annotations

import base64
import logging
from dataclasses import replace
from datetime import datetime, timedelta

from cryptography.hazmat.primitives.serialization import pkcs12
from fastapi.testclient import TestClient

from roost.config import load_config
from roost.constants import DOOR_DEVICES_MAX
from roost.door.certs import ensure_ca
from roost.door.devices import DeviceList
from roost.door.paths import DoorPaths, RelayConfig, door_paths, write_relay
from roost.door.paths import ensure_root
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.gateway.routes import door as door_routes
from roost.timezones import local_tz

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
RELAY = RelayConfig(host="relay.example.net", port=8443, tunnel_port=20022, ssh_user="tunnel", unit="netfwd-3fa1")
RELAY_URL = "https://relay.example.net:8443"
NO_RELAY = {"detail": "The phone relay isn't set up on this Mac yet."}
BROKEN_LIST = {"detail": "Roost couldn't read its phone list. Try again in a moment."}


def _paths() -> DoorPaths:
    return door_paths(load_config().database_dir)


def _set_up_relay() -> DoorPaths:
    paths = _paths()
    ensure_ca(paths)
    write_relay(paths, RELAY)
    return paths


def _client(name: str = "alice") -> TestClient:
    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={"username": name, "password": "pw-123456"}, headers=ORIGIN)
    assert r.status_code == 201
    return client


def _two_users(client: TestClient) -> tuple[dict[str, str], dict[str, str]]:
    """Alice (the install's account) and Bob (made in the store, then logged in): each one's cookies, on one app."""
    r = client.post("/api/auth/register", json={"username": "alice", "password": "pw-123456"}, headers=ORIGIN)
    assert r.status_code == 201
    alice = dict(client.cookies)
    client.portal.call(register_user, load_config(), "bob", "pw-123456")
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": "bob", "password": "pw-123456"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return alice, dict(client.cookies)


def _as(client: TestClient, cookies: dict[str, str]) -> TestClient:
    client.cookies.clear()
    client.cookies.update(cookies)
    return client


def _add(client: TestClient) -> dict:
    r = client.post("/api/door/devices", headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def test_door_says_not_configured_without_relay_json():
    with _client() as client:
        r = client.get("/api/door")
    assert r.status_code == 200
    assert r.json() == {"configured": False, "relay_url": None, "devices": []}


def test_add_answers_409_without_a_relay():
    with _client() as client:
        r = client.post("/api/door/devices", headers=ORIGIN)
    assert r.status_code == 409 and r.json() == NO_RELAY
    assert DeviceList.load(_paths()) == ()


def test_a_broken_relay_json_counts_as_not_set_up(caplog):
    paths = _paths()
    ensure_ca(paths)
    paths.relay.write_text("{not json", encoding="utf-8")
    with _client() as client, caplog.at_level(logging.WARNING, logger="roost.gateway.routes.door"):
        listed = client.get("/api/door")
        added = client.post("/api/door/devices", headers=ORIGIN)
    assert listed.status_code == 200 and listed.json()["configured"] is False and listed.json()["relay_url"] is None
    assert added.status_code == 409 and added.json() == NO_RELAY
    assert any("relay" in record.getMessage() for record in caplog.records)
    assert "relay.example.net" not in caplog.text


def test_add_returns_a_p12_once_and_lists_the_device_without_secrets(caplog):
    paths = _set_up_relay()
    with _client() as client, caplog.at_level(logging.DEBUG):
        made = _add(client)
        listed = client.get("/api/door").json()
    assert set(made) == {"id", "label", "p12", "password", "ca_pem", "relay_url"}
    assert made["relay_url"] == RELAY_URL and made["ca_pem"] == paths.ca_cert.read_text()
    assert made["label"] in {door_routes._label(datetime.now(local_tz()) + timedelta(days=d)) for d in (-1, 0)}
    key, cert, _ = pkcs12.load_key_and_certificates(base64.b64decode(made["p12"], validate=True),
                                                    made["password"].encode())
    assert key is not None and cert is not None
    [stored] = DeviceList.load(paths)
    assert stored.id == made["id"] and len(stored.id) == 32
    assert listed["configured"] is True and listed["relay_url"] == RELAY_URL
    assert listed["devices"] == [{"id": made["id"], "label": made["label"], "created_at": stored.created_at}]
    text = str(listed)
    assert "p12" not in text and "password" not in text and "fingerprint" not in text
    assert stored.fingerprint not in text
    # The one-time secrets are never logged and never written on the Mac.
    assert made["password"] not in caplog.text and made["p12"] not in caplog.text
    for file in paths.root.iterdir():
        assert made["password"].encode() not in file.read_bytes()


def test_another_users_device_is_404_and_stays():
    paths = _set_up_relay()
    with TestClient(create_app()) as client:
        alice_cookies, bob_cookies = _two_users(client)
        made = _add(_as(client, alice_cookies))
        bob = _as(client, bob_cookies)
        assert bob.get("/api/door").json()["devices"] == []
        assert bob.delete(f"/api/door/devices/{made['id']}", headers=ORIGIN).status_code == 404
        assert [d.id for d in DeviceList.load(paths)] == [made["id"]]
        alice = _as(client, alice_cookies)
        assert alice.delete("/api/door/devices/no-such-phone", headers=ORIGIN).status_code == 404
        gone = alice.delete(f"/api/door/devices/{made['id']}", headers=ORIGIN)
        assert gone.status_code == 204 and gone.content == b""
        assert DeviceList.load(paths) == ()
        assert alice.delete(f"/api/door/devices/{made['id']}", headers=ORIGIN).status_code == 404


def test_the_eleventh_phone_is_409():
    paths = _set_up_relay()
    with TestClient(create_app()) as client:
        alice_cookies, bob_cookies = _two_users(client)
        alice = _as(client, alice_cookies)
        for _ in range(DOOR_DEVICES_MAX):
            _add(alice)
        r = alice.post("/api/door/devices", headers=ORIGIN)
        assert r.status_code == 409
        assert r.json() == {"detail": "This account already has 10 phones. Remove one first."}
        assert len(DeviceList.load(paths)) == DOOR_DEVICES_MAX
        _add(_as(client, bob_cookies))  # the cap is per account
        assert len(DeviceList.load(paths)) == DOOR_DEVICES_MAX + 1


def test_mutations_need_the_origin():
    paths = _set_up_relay()
    with _client() as client:
        made = _add(client)
        assert client.post("/api/door/devices").status_code == 403
        assert client.post("/api/door/devices", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.delete(f"/api/door/devices/{made['id']}").status_code == 403
        assert len(DeviceList.load(paths)) == 1


def test_the_routes_need_a_signed_in_user():
    _set_up_relay()
    with TestClient(create_app()) as client:
        assert client.get("/api/door").status_code == 401
        assert client.post("/api/door/devices", headers=ORIGIN).status_code == 401
        assert client.delete("/api/door/devices/abc", headers=ORIGIN).status_code == 401


def test_a_broken_phone_list_is_503_never_a_traceback():
    paths = _set_up_relay()
    with _client() as client:
        made = _add(client)
        paths.devices.write_text("{half", encoding="utf-8")
        for r in (client.get("/api/door"), client.post("/api/door/devices", headers=ORIGIN),
                  client.delete(f"/api/door/devices/{made['id']}", headers=ORIGIN)):
            assert r.status_code == 503 and r.json() == BROKEN_LIST


def test_a_relay_without_its_ca_is_503_and_adds_nothing():
    paths = _paths()
    ensure_root(paths)
    write_relay(paths, RELAY)
    with _client() as client:
        r = client.post("/api/door/devices", headers=ORIGIN)
    assert r.status_code == 503
    assert r.json() == {"detail": "Roost couldn't make this phone's certificate. Run the relay setup again."}
    assert DeviceList.load(paths) == ()


def test_a_device_id_that_is_not_one_roost_made_is_404():
    _set_up_relay()
    with _client() as client:
        assert client.delete("/api/door/devices/" + "x" * 200, headers=ORIGIN).status_code == 404


def test_a_phone_that_comes_in_through_the_relay_passes_the_origin_check():
    _set_up_relay()  # before the app reads its config
    with _client() as client:
        assert client.post("/api/door/devices", headers={"Origin": RELAY_URL}).status_code == 201
        assert client.post("/api/door/devices", headers={"Origin": "https://relay.example.net"}).status_code == 403


def test_a_relay_json_that_cant_be_opened_counts_as_not_set_up():
    paths = _paths()
    ensure_ca(paths)
    paths.relay.mkdir()  # a directory where the file should be: reading it is an OSError
    with _client() as client:
        listed = client.get("/api/door")
        added = client.post("/api/door/devices", headers=ORIGIN)
    assert listed.status_code == 200
    assert listed.json() == {"configured": False, "relay_url": None, "devices": []}
    assert added.status_code == 409 and added.json() == NO_RELAY


def test_the_label_never_depends_on_the_process_locale():
    from roost.gateway.routes import door

    class _OtherLocale(datetime):
        def __format__(self, spec: str) -> str:  # what %b would give under another locale
            return "dic" if spec == "%b" else super().__format__(spec)

    assert door._label(_OtherLocale(2026, 12, 11)) == "Phone · 11 Dec"
    assert [door._label(datetime(2026, month, 1)) for month in (1, 5, 9)] == [
        "Phone · 1 Jan", "Phone · 1 May", "Phone · 1 Sep"]
    assert len(door._MONTHS) == 12


def test_a_relay_set_up_after_the_gateway_started_asks_for_a_restart():
    with _client() as client:  # the app read its config before the relay existed
        paths = _set_up_relay()
        listed = client.get("/api/door")
        added = client.post("/api/door/devices", headers=ORIGIN)
    assert listed.status_code == 200 and listed.json()["configured"] is True
    assert added.status_code == 409
    assert added.json() == {"detail": "Restart Roost to finish the relay setup."}
    assert DeviceList.load(paths) == ()


def test_a_relay_moved_after_the_gateway_started_asks_for_a_restart():
    paths = _set_up_relay()
    with _client() as client:
        write_relay(paths, replace(RELAY, port=9443))
        added = client.post("/api/door/devices", headers=ORIGIN)
    assert added.status_code == 409 and added.json() == {"detail": "Restart Roost to finish the relay setup."}
    assert DeviceList.load(paths) == ()


def test_the_answer_with_the_certificate_is_never_stored():
    _set_up_relay()
    with _client() as client:
        r = client.post("/api/door/devices", headers=ORIGIN)
    assert r.status_code == 201
    assert r.headers["cache-control"] == "no-store"
