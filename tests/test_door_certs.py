"""The door's CA, its server certificate, a phone's certificate and the relay file."""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from roost.constants import DOOR_CA_DAYS, DOOR_CERT_BACKDATE_S, DOOR_DEVICE_DAYS, DOOR_SERVER_DAYS
from roost.door.certs import ensure_ca, fingerprint_of, issue_device_cert, issue_server_cert
from roost.door.paths import DoorError, DoorPaths, RelayConfig, door_paths, read_relay, relay_origin, write_relay

RELAY_NAME = "relay.example.net"
RELAY_IP = "203.0.113.7"
DEVICE_ID = "0f3a9c1e7b2d4a55"

UNIT = "netfwd-3fa1"


def _paths(tmp_path: Path) -> DoorPaths:
    return door_paths(tmp_path / "data")


def _cert(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def _mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


def _names(cert: x509.Certificate) -> str:
    """A certificate's subject and SANs as one lowercased text."""
    parts = [cert.subject.rfc4514_string()]
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        san = []
    parts.extend(str(name.value) for name in san)
    return " ".join(parts).lower()


def _span(days: int) -> dt.timedelta:
    """How long a certificate of that many days is valid: the days, plus the minutes it is backdated."""
    return dt.timedelta(days=days, seconds=DOOR_CERT_BACKDATE_S)


def _assert_validity(cert: x509.Certificate, days: int) -> None:
    now = dt.datetime.now(dt.UTC)
    assert cert.not_valid_after_utc - cert.not_valid_before_utc == _span(days)
    started = now - cert.not_valid_before_utc
    assert dt.timedelta(seconds=DOOR_CERT_BACKDATE_S) <= started < dt.timedelta(seconds=DOOR_CERT_BACKDATE_S + 60)


def test_door_paths_live_under_the_data_dir(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert paths.root == tmp_path / "data" / "door"
    files = (paths.ca_cert, paths.ca_key, paths.server_cert, paths.server_key,
             paths.devices, paths.relay, paths.ssh_key, paths.known_hosts)
    assert len(set(files)) == len(files)
    assert all(f.parent == paths.root for f in files)
    with pytest.raises(AttributeError):
        paths.root = tmp_path  # type: ignore[misc]


def test_the_ca_is_made_once_and_its_key_is_0600(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    key, cert = paths.ca_key.read_bytes(), paths.ca_cert.read_bytes()
    ensure_ca(paths)
    assert paths.ca_key.read_bytes() == key
    assert paths.ca_cert.read_bytes() == cert
    assert _mode(paths.ca_key) == 0o600
    assert _mode(paths.ca_cert) == 0o600
    assert _mode(paths.root) == 0o700
    ca = _cert(paths.ca_cert)
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    assert DOOR_CERT_BACKDATE_S == 300
    _assert_validity(ca, DOOR_CA_DAYS)
    loaded = serialization.load_pem_private_key(key, password=None)
    assert isinstance(loaded, ec.EllipticCurvePrivateKey)
    assert isinstance(loaded.curve, ec.SECP256R1)


def test_a_ca_key_without_its_certificate_is_refused(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    key = paths.ca_key.read_bytes()
    paths.ca_cert.unlink()
    with pytest.raises(DoorError):
        ensure_ca(paths)
    assert paths.ca_key.read_bytes() == key
    assert not paths.ca_cert.exists()  # never a new CA under a new name


def test_a_ca_certificate_without_its_key_is_never_replaced(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    cert = paths.ca_cert.read_bytes()
    paths.ca_key.unlink()
    with pytest.raises(DoorError):
        ensure_ca(paths)
    assert paths.ca_cert.read_bytes() == cert
    assert not paths.ca_key.exists()


def test_no_certificate_names_roost(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    issue_server_cert(paths, RELAY_NAME)
    issued = issue_device_cert(paths, DEVICE_ID)
    _key, device, _more = pkcs12.load_key_and_certificates(issued.p12, issued.password.encode())
    assert device is not None
    for cert in (_cert(paths.ca_cert), _cert(paths.server_cert), device):
        assert "roost" not in _names(cert)
    cn = device.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    assert cn == f"d-{DEVICE_ID[:8]}"
    assert "roost" not in _names(x509.load_pem_x509_certificate(issued.ca_pem.encode()))


def test_the_server_cert_carries_the_relay_address_as_ip_or_dns(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    issue_server_cert(paths, RELAY_IP)
    by_ip = _cert(paths.server_cert)
    san = by_ip.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.IPAddress) == [ipaddress.ip_address(RELAY_IP)]
    assert san.get_values_for_type(x509.DNSName) == []
    first_key = paths.server_key.read_bytes()

    issue_server_cert(paths, RELAY_NAME.upper())
    by_name = _cert(paths.server_cert)
    san = by_name.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == [RELAY_NAME]
    assert san.get_values_for_type(x509.IPAddress) == []
    assert paths.server_key.read_bytes() != first_key  # the old one is replaced
    assert _mode(paths.server_key) == 0o600
    assert by_name.issuer == _cert(paths.ca_cert).subject
    _assert_validity(by_name, DOOR_SERVER_DAYS)
    eku = by_name.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.SERVER_AUTH in eku
    _cert(paths.ca_cert).public_key().verify(
        by_name.signature, by_name.tbs_certificate_bytes, ec.ECDSA(by_name.signature_hash_algorithm)
    )


@pytest.mark.parametrize("host", ["", "   ", "bad host", "a..b", "-x.example.net", "my-roost.example.net", "x" * 300])
def test_a_bad_server_address_is_refused(tmp_path: Path, host: str) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    with pytest.raises(DoorError):
        issue_server_cert(paths, host)
    assert not paths.server_cert.exists()


def test_a_device_cert_opens_with_its_password_and_chains_to_the_ca(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    issued = issue_device_cert(paths, DEVICE_ID)
    key, cert, _more = pkcs12.load_key_and_certificates(issued.p12, issued.password.encode())
    ca = _cert(paths.ca_cert)
    assert cert is not None and isinstance(key, ec.EllipticCurvePrivateKey)
    assert isinstance(key.curve, ec.SECP256R1)
    assert cert.issuer == ca.subject
    ca.public_key().verify(cert.signature, cert.tbs_certificate_bytes, ec.ECDSA(cert.signature_hash_algorithm))
    assert issued.fingerprint == fingerprint_of(cert.public_bytes(serialization.Encoding.DER))
    assert issued.fingerprint == issued.fingerprint.lower() and len(issued.fingerprint) == 64
    assert DOOR_DEVICE_DAYS == 825
    _assert_validity(cert, DOOR_DEVICE_DAYS)
    eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.CLIENT_AUTH in eku
    assert cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    assert issued.ca_pem == paths.ca_cert.read_text()
    with pytest.raises(ValueError):
        pkcs12.load_key_and_certificates(issued.p12, b"not the password")
    other = issue_device_cert(paths, "9" * 16)
    assert other.password != issued.password and other.fingerprint != issued.fingerprint


def test_an_issued_cert_does_not_print_its_key_or_password(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    issued = issue_device_cert(paths, DEVICE_ID)
    for text in (repr(issued), str(issued)):
        assert issued.password not in text
        assert repr(issued.p12) not in text and "p12" not in text and "password" not in text
        assert issued.fingerprint in text


def test_the_device_key_is_never_written(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    issue_server_cert(paths, RELAY_IP)

    def snapshot() -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in paths.root.iterdir()}

    before = snapshot()
    issued = issue_device_cert(paths, DEVICE_ID)
    assert snapshot() == before
    for blob in before.values():
        assert issued.password.encode() not in blob


@pytest.mark.parametrize("device_id", ["", "has space", "../etc", "x" * 65])
def test_a_bad_device_id_is_refused(tmp_path: Path, device_id: str) -> None:
    paths = _paths(tmp_path)
    ensure_ca(paths)
    with pytest.raises(DoorError):
        issue_device_cert(paths, device_id)


def test_a_device_cert_needs_the_ca(tmp_path: Path) -> None:
    with pytest.raises(DoorError):
        issue_device_cert(_paths(tmp_path), DEVICE_ID)
    with pytest.raises(DoorError):
        issue_server_cert(_paths(tmp_path), RELAY_IP)


def test_relay_config_round_trips_and_gives_its_origin(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert read_relay(paths) is None
    config = RelayConfig(host="Relay.Example.NET", port=4443, tunnel_port=14443, ssh_user="tunnel", unit="netfwd-3fa1")
    write_relay(paths, config)
    assert read_relay(paths) == config
    assert _mode(paths.relay) == 0o600
    assert _mode(paths.root) == 0o700
    assert relay_origin(config) == "https://relay.example.net:4443"
    assert relay_origin(RelayConfig(RELAY_IP, 8443, 18443, "tunnel", UNIT)) == "https://203.0.113.7:8443"
    assert relay_origin(RelayConfig("2001:db8::7", 8443, 18443, "tunnel", UNIT)) == "https://[2001:db8::7]:8443"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"host": "", "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 0, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 70000, "ssh_user": "tunnel", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "a b", "unit": "netfwd-3fa1"},
        {"host": "bad host/", "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "roostfwd", "unit": "netfwd-3fa1"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": ""},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "a b; reboot"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "roost-fwd"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "Netfwd"},
        {"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel", "unit": "x" * 33},
    ],
)
def test_a_bad_relay_config_is_refused(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        RelayConfig(**kwargs)


@pytest.mark.parametrize(
    "text",
    ["{not json", "[]", json.dumps({"host": RELAY_NAME}), json.dumps(
        {"host": RELAY_NAME, "port": "x", "tunnel_port": 1, "ssh_user": "tunnel", "unit": "netfwd-3fa1"})],
)
def test_a_broken_relay_file_says_so(tmp_path: Path, text: str) -> None:
    paths = _paths(tmp_path)
    write_relay(paths, RelayConfig(RELAY_NAME, 4443, 14443, "tunnel", "netfwd-3fa1"))
    paths.relay.write_text(text)
    with pytest.raises(DoorError):
        read_relay(paths)


def test_a_relay_file_from_before_the_unit_name_asks_for_setup_again(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    write_relay(paths, RelayConfig(RELAY_NAME, 4443, 14443, "tunnel", UNIT))
    paths.relay.write_text(json.dumps({"host": RELAY_NAME, "port": 4443, "tunnel_port": 14443, "ssh_user": "tunnel"}))
    with pytest.raises(DoorError) as refused:
        read_relay(paths)
    assert str(refused.value) == "The relay's settings file can't be read. Run the relay setup again."
