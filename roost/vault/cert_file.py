"""Vault: certificates, the file itself (owner, 2026-12-03, docs/plans/2026-12-03-roost-vault-certificates.md C1, C4).

``open_certificate`` opens a .p12/.pfx once with its password and keeps only what Roost seals: the private key
(unencrypted PKCS#8 PEM, sealed by the store), the certificate and its chain, plus the holder, issuer and expiry
shown on the list. The password is never kept. Anything wrong is one ``CertificateRefused`` in fixed words that
never echoes the file or the password. ``repack`` makes the fresh .p12 an install sends to the computer, under a
one-time password. ``normalise_cert_site`` reads a Use on site."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from roost.constants import CERT_NSS_NICKNAME, VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_ONE_TIME_PASSWORD_BYTES
from roost.vault.models import normalise_host

CERT_REFUSED_TEXT: Final = "That file or password didn't work."
_LABEL: Final = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class CertificateRefused(ValueError):
    """The file can't be used: too big, not a .p12, a wrong password, no key or certificate, or expired."""

    def __init__(self) -> None:
        super().__init__(CERT_REFUSED_TEXT)


@dataclass(frozen=True)
class OpenedCertificate:
    holder: str
    issuer: str
    not_after: str                          # UTC ISO
    bundle: str = field(repr=False)         # PEM: private key (PKCS#8) + certificate + chain


def _cn(name: x509.Name) -> str:
    found = name.get_attributes_for_oid(NameOID.COMMON_NAME)
    value = found[0].value if found else ""
    text = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
    return text.strip() or name.rfc4514_string()


def _load(data: bytes, password: str) -> tuple[object, x509.Certificate, list[x509.Certificate]]:
    if not data or len(data) > VAULT_CERT_FILE_MAX_BYTES:
        raise CertificateRefused()
    try:
        key, cert, chain = pkcs12.load_key_and_certificates(data, password.encode("utf-8"))
    except (ValueError, TypeError, UnicodeError):
        raise CertificateRefused() from None
    if key is None or cert is None:
        raise CertificateRefused()
    return key, cert, list(chain or ())


def _pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")


def open_certificate(data: bytes, password: str) -> OpenedCertificate:
    """Open the file once. ``CertificateRefused`` for anything wrong."""
    key, cert, chain = _load(data, password)
    not_after = cert.not_valid_after_utc
    if not_after <= datetime.now(timezone.utc):
        raise CertificateRefused()
    key_pem = key.private_bytes(  # type: ignore[attr-defined]
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    bundle = key_pem.decode("ascii") + _pem(cert) + "".join(_pem(extra) for extra in chain)
    return OpenedCertificate(holder=_cn(cert.subject), issuer=_cn(cert.issuer),
                             not_after=not_after.isoformat(), bundle=bundle)


def repack(bundle: str) -> tuple[bytes, str]:
    """A fresh .p12 of a sealed bundle (nickname ``CERT_NSS_NICKNAME``) under a new one-time password."""
    try:
        raw = bundle.encode("ascii")
        key = serialization.load_pem_private_key(raw, password=None)
        cert, *chain = x509.load_pem_x509_certificates(raw)
    except (ValueError, TypeError, UnicodeError):
        raise CertificateRefused() from None
    one_time = secrets.token_urlsafe(VAULT_CERT_ONE_TIME_PASSWORD_BYTES)
    data = pkcs12.serialize_key_and_certificates(
        CERT_NSS_NICKNAME.encode("ascii"), key, cert, chain or None,  # type: ignore[arg-type]
        serialization.BestAvailableEncryption(one_time.encode("ascii")))
    return data, one_time


def normalise_cert_site(text: str) -> str:
    """A Use on site: a lower-case host of two labels or more, never a bare top-level name, an address of digits
    or a wildcard. ``gob.es`` is allowed. An empty string when refused."""
    if "*" in (text or ""):
        return ""
    host = normalise_host(text)
    labels = host.split(".")
    if len(labels) < 2 or labels[-1].isdigit() or not all(_LABEL.match(label) for label in labels):
        return ""
    return host
