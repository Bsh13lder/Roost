"""Vault: certificates over HTTP (owner, 2026-12-03, docs/plans/2026-12-03-roost-vault-certificates.md C1, C2).

- ``GET /api/vault/certificates``: your certificates: label, holder, issuer, Use on sites, expiry and dates.
- ``POST /api/vault/certificates``: add one: the .p12/.pfx file (base64), its password, a label and Use on sites.
  The file is opened once; the password is never stored.
- ``PATCH /api/vault/certificates/{id}``: a new label and/or Use on sites.
- ``DELETE /api/vault/certificates/{id}``.

No reply holds the key or a password. Bodies are validated by hand, so a refusal never echoes what was sent
(FastAPI's own 422 would). Another user's certificate is a 404."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any, Final

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from roost.constants import (
    VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_LABEL_MAX_CHARS, VAULT_CERT_PASSWORD_MAX_CHARS, VAULT_CERT_SITES_MAX,
    VAULT_HOST_MAX_CHARS,
)
from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.vault.cert_file import CERT_REFUSED_TEXT, CertificateRefused, normalise_cert_site, open_certificate
from roost.vault.certificates import (
    CertificateNotFound, CertificatesFull, NewCertificate, SavedCertificate, VaultCertificateStore,
)

vault_certificates_router = APIRouter(prefix="/api/vault/certificates", tags=["vault"])

CERT_PATCH_TEXT: Final = "Send a label of 1 to 80 characters and/or 1 to 10 sites, like gob.es."
CERT_GONE_TEXT: Final = "That certificate isn't in Vault: certificates."
CERTS_FULL_TEXT: Final = "Vault: certificates is full. Delete a certificate you no longer use first."
_FILE_B64_MAX: Final = 4 * -(-VAULT_CERT_FILE_MAX_BYTES // 3)        # base64 of the largest file Roost accepts
_BODY_MAX_BYTES: Final = _FILE_B64_MAX + 16384                        # the file plus password, label and sites

Site = Annotated[str, StringConstraints(min_length=1, max_length=VAULT_HOST_MAX_CHARS)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=VAULT_CERT_LABEL_MAX_CHARS)]


class CertificateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    file_b64: str = Field(min_length=1, max_length=_FILE_B64_MAX)
    password: str = Field(min_length=1, max_length=VAULT_CERT_PASSWORD_MAX_CHARS)
    label: Label
    sites: list[Site] = Field(min_length=1, max_length=VAULT_CERT_SITES_MAX)


class CertificatePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    label: Label | None = None
    sites: list[Site] | None = Field(default=None, min_length=1, max_length=VAULT_CERT_SITES_MAX)


class SavedCertificateOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: str
    holder: str
    issuer: str
    sites: list[str]
    not_after: str
    created_at: str
    last_used_at: str | None


def certificate_out(cert: SavedCertificate) -> SavedCertificateOut:
    return SavedCertificateOut(id=cert.id, label=cert.label, holder=cert.holder, issuer=cert.issuer,
                               sites=list(cert.sites), not_after=cert.not_after, created_at=cert.created_at,
                               last_used_at=cert.last_used_at)


def _store(request: Request) -> VaultCertificateStore:
    return request.app.state.vault_certificates


def _refuse(text: str) -> HTTPException:
    return HTTPException(status_code=422, detail=text)


async def _body(request: Request, model: type[BaseModel], text: str) -> Any:
    """The body, or a 422 in fixed words that never says what was sent."""
    raw = await request.body()
    if len(raw) > _BODY_MAX_BYTES:
        raise _refuse(text)
    try:
        return model.model_validate_json(raw)
    except (ValueError, ValidationError):
        raise _refuse(text) from None


def _clean_sites(sites: list[str], text: str) -> tuple[str, ...]:
    """Each site normalised (any bad one refuses the lot), deduped in order."""
    cleaned = tuple(normalise_cert_site(site) for site in sites)
    if not all(cleaned):
        raise _refuse(text)
    return tuple(dict.fromkeys(cleaned))


def _clean_label(label: str, text: str) -> str:
    cleaned = " ".join(label.split())
    if not cleaned:
        raise _refuse(text)
    return cleaned


def _file_bytes(file_b64: str) -> bytes:
    try:
        data = base64.b64decode(file_b64, validate=True)
    except (binascii.Error, ValueError):
        raise _refuse(CERT_REFUSED_TEXT) from None
    if not data or len(data) > VAULT_CERT_FILE_MAX_BYTES:
        raise _refuse(CERT_REFUSED_TEXT)
    return data


@vault_certificates_router.get("")
async def list_certificates(request: Request, user: CurrentUser) -> list[SavedCertificateOut]:
    return [certificate_out(cert) for cert in await _store(request).list(user.id)]


@vault_certificates_router.post("", status_code=201, dependencies=[RequireOrigin])
async def add_certificate(request: Request, user: CurrentUser) -> SavedCertificateOut:
    body: CertificateIn = await _body(request, CertificateIn, CERT_REFUSED_TEXT)
    label = _clean_label(body.label, CERT_REFUSED_TEXT)
    sites = _clean_sites(body.sites, CERT_REFUSED_TEXT)
    try:
        opened = open_certificate(_file_bytes(body.file_b64), body.password)
    except CertificateRefused:
        raise _refuse(CERT_REFUSED_TEXT) from None
    try:
        saved = await _store(request).save(user.id, NewCertificate(label=label, sites=sites, opened=opened))
    except CertificatesFull:
        raise HTTPException(status_code=409, detail=CERTS_FULL_TEXT) from None
    return certificate_out(saved)


@vault_certificates_router.patch("/{cert_id}", dependencies=[RequireOrigin])
async def patch_certificate(cert_id: str, request: Request, user: CurrentUser) -> SavedCertificateOut:
    body: CertificatePatchIn = await _body(request, CertificatePatchIn, CERT_PATCH_TEXT)
    if body.label is None and body.sites is None:
        raise _refuse(CERT_PATCH_TEXT)
    label = _clean_label(body.label, CERT_PATCH_TEXT) if body.label is not None else None
    sites = _clean_sites(body.sites, CERT_PATCH_TEXT) if body.sites is not None else None
    try:
        return certificate_out(await _store(request).patch(user.id, cert_id, label=label, sites=sites))
    except CertificateNotFound:
        raise HTTPException(status_code=404, detail=CERT_GONE_TEXT) from None


@vault_certificates_router.delete("/{cert_id}", status_code=204, dependencies=[RequireOrigin])
async def delete_certificate(cert_id: str, request: Request, user: CurrentUser) -> None:
    try:
        await _store(request).delete(user.id, cert_id)
    except CertificateNotFound:
        raise HTTPException(status_code=404, detail=CERT_GONE_TEXT) from None
