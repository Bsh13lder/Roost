"""The door's own small CA, its server certificate and a phone's certificate.

The CA signs two kinds of certificate: the one the door shows a phone, and
the one a phone shows the door. No subject or SAN says whose they are: the
CA's and the server's names are random, a phone's is ``d-<id start>``.
A phone's private key and its PKCS#12 password are returned once and are
never written on the Mac.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import secrets
from dataclasses import dataclass, field

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from roost.constants import (
    DOOR_CA_DAYS,
    DOOR_CERT_BACKDATE_S,
    DOOR_DEVICE_DAYS,
    DOOR_DEVICE_ID_MAX_CHARS,
    DOOR_DEVICE_NAME_ID_CHARS,
    DOOR_DEVICE_NAME_PREFIX,
    DOOR_FORBIDDEN_NAME,
    DOOR_NAME_HEX_BYTES,
    DOOR_P12_PASSWORD_BYTES,
    DOOR_SERVER_DAYS,
)
from roost.door.paths import DoorError, DoorPaths, clean_host, host_address, write_private

_DEVICE_ID = re.compile(rf"[A-Za-z0-9_-]{{1,{DOOR_DEVICE_ID_MAX_CHARS}}}")


@dataclass(frozen=True)
class IssuedCert:
    """A phone's certificate, handed over once: the PKCS#12 file, its password, and what to trust."""

    p12: bytes = field(repr=False)        # holds the phone's private key: never printed
    password: str = field(repr=False)
    fingerprint: str
    ca_pem: str


@dataclass(frozen=True)
class _Ca:
    key: ec.EllipticCurvePrivateKey
    cert: x509.Certificate


def fingerprint_of(der: bytes) -> str:
    """A certificate's fingerprint: the sha256 of its DER bytes, lowercase hex."""
    return hashlib.sha256(der).hexdigest()


def _random_name() -> str:
    return secrets.token_hex(DOOR_NAME_HEX_BYTES)


def _subject(common_name: str) -> x509.Name:
    if DOOR_FORBIDDEN_NAME in common_name.lower():
        raise DoorError("That name can't go into a certificate.")
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def _builder(subject: x509.Name, issuer: x509.Name, public_key: ec.EllipticCurvePublicKey,
             days: int) -> x509.CertificateBuilder:
    issued = dt.datetime.now(dt.UTC).replace(microsecond=0)
    start = issued - dt.timedelta(seconds=DOOR_CERT_BACKDATE_S)  # a phone's clock may run behind
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(issued + dt.timedelta(days=days))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
    )


def _key_usage(*, signs_certs: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not signs_certs, key_cert_sign=signs_certs, crl_sign=signs_certs,
        content_commitment=False, key_encipherment=False, data_encipherment=False,
        key_agreement=False, encipher_only=False, decipher_only=False,
    )


def _ca_cert(key: ec.EllipticCurvePrivateKey) -> x509.Certificate:
    name = _subject(_random_name())
    return (
        _builder(name, name, key.public_key(), DOOR_CA_DAYS)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_key_usage(signs_certs=True), critical=True)
        .sign(key, hashes.SHA256())
    )


def _leaf(ca: _Ca, subject: x509.Name, public_key: ec.EllipticCurvePublicKey, days: int,
          usage: x509.ObjectIdentifier, san: x509.SubjectAlternativeName | None) -> x509.Certificate:
    builder = (
        _builder(subject, ca.cert.subject, public_key, days)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_key_usage(signs_certs=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.key.public_key()), critical=False)
    )
    if san is not None:
        builder = builder.add_extension(san, critical=False)
    return builder.sign(ca.key, hashes.SHA256())


def _load_ca_key(paths: DoorPaths) -> ec.EllipticCurvePrivateKey:
    try:
        key = serialization.load_pem_private_key(paths.ca_key.read_bytes(), password=None)
    except (OSError, ValueError, TypeError) as exc:
        raise DoorError("The door's CA key can't be read. Run the relay setup again.") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise DoorError("The door's CA key is not the kind Roost makes.")
    return key


def _load_ca(paths: DoorPaths) -> _Ca:
    key = _load_ca_key(paths)
    try:
        cert = x509.load_pem_x509_certificate(paths.ca_cert.read_bytes())
    except (OSError, ValueError) as exc:
        raise DoorError("The door's CA certificate can't be read. Run the relay setup again.") from exc
    return _Ca(key=key, cert=cert)


def ensure_ca(paths: DoorPaths) -> None:
    """Make the CA once. Half a CA is refused: an existing key or certificate is never replaced or re-made."""
    has_key, has_cert = paths.ca_key.exists(), paths.ca_cert.exists()
    if has_key and has_cert:
        return
    if has_cert:
        raise DoorError("The door's CA certificate is here but its key is missing, so nothing was changed.")
    if has_key:
        raise DoorError("The door's CA key is here but its certificate is missing, so nothing was changed.")
    key = ec.generate_private_key(ec.SECP256R1())
    write_private(paths, paths.ca_key, _key_pem(key))
    write_private(paths, paths.ca_cert, _ca_cert(key).public_bytes(serialization.Encoding.PEM))


def _server_san(host: str) -> x509.SubjectAlternativeName:
    name = clean_host(host)
    address = host_address(name)
    if address is not None:
        return x509.SubjectAlternativeName([x509.IPAddress(address)])
    if DOOR_FORBIDDEN_NAME in name:
        raise DoorError("The relay's address can't have Roost's name in it.")
    return x509.SubjectAlternativeName([x509.DNSName(name)])


def issue_server_cert(paths: DoorPaths, host: str) -> None:
    """Give the door a fresh key and certificate for the relay's address, replacing the old ones."""
    san = _server_san(host)
    ca = _load_ca(paths)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = _leaf(ca, _subject(_random_name()), key.public_key(), DOOR_SERVER_DAYS,
                 ExtendedKeyUsageOID.SERVER_AUTH, san)
    write_private(paths, paths.server_key, _key_pem(key))
    write_private(paths, paths.server_cert, cert.public_bytes(serialization.Encoding.PEM))


def issue_device_cert(paths: DoorPaths, device_id: str) -> IssuedCert:
    """Make one phone's key and certificate. Nothing about them is written on the Mac."""
    if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
        raise DoorError("That phone's id is not one Roost made.")
    ca = _load_ca(paths)
    common_name = DOOR_DEVICE_NAME_PREFIX + device_id[:DOOR_DEVICE_NAME_ID_CHARS]
    key = ec.generate_private_key(ec.SECP256R1())
    cert = _leaf(ca, _subject(common_name), key.public_key(), DOOR_DEVICE_DAYS,
                 ExtendedKeyUsageOID.CLIENT_AUTH, None)
    password = secrets.token_urlsafe(DOOR_P12_PASSWORD_BYTES)
    p12 = pkcs12.serialize_key_and_certificates(
        common_name.encode("ascii"), key, cert, None,
        serialization.BestAvailableEncryption(password.encode("ascii")),
    )
    return IssuedCert(
        p12=p12,
        password=password,
        fingerprint=fingerprint_of(cert.public_bytes(serialization.Encoding.DER)),
        ca_pem=ca.cert.public_bytes(serialization.Encoding.PEM).decode("ascii"),
    )
