"""In-memory test certificates for Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md): a small
CA, a client certificate it issued, packed as PKCS#12 with or without its key, valid or expired."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

P12_PASSWORD = "Fnmt-p4ss!"
HOLDER = "ANA GARCIA LOPEZ - 12345678Z"
ISSUER = "AC FNMT Usuarios"


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "ES"), x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject: x509.Name, issuer: x509.Name, key: ec.EllipticCurvePrivateKey,
          signer: ec.EllipticCurvePrivateKey, days: int, ca: bool) -> x509.Certificate:
    now = datetime.now(timezone.utc)
    start, end = (now - timedelta(days=400), now - timedelta(days=1)) if days < 0 else (now - timedelta(days=1),
                                                                                     now + timedelta(days=days))
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            .sign(signer, hashes.SHA256()))


def make_p12(*, days: int = 365, with_key: bool = True, password: str = P12_PASSWORD,
             holder: str = HOLDER, issuer: str = ISSUER) -> bytes:
    """A client certificate issued by a small CA, as a .p12 under ``password``. ``days`` < 0 makes it expired."""
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _cert(_name(issuer), _name(issuer), ca_key, ca_key, 3650, ca=True)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = _cert(_name(holder), _name(issuer), key, ca_key, days, ca=False)
    return pkcs12.serialize_key_and_certificates(
        b"test", key if with_key else None, cert, [ca],
        serialization.BestAvailableEncryption(password.encode()))


def make_p12_no_cert(password: str = P12_PASSWORD) -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    return pkcs12.serialize_key_and_certificates(b"test", key, None, None,
                                                 serialization.BestAvailableEncryption(password.encode()))
