"""Vault: certificates, the file (docs/plans/2026-12-03-roost-vault-certificates.md C1): a .p12 opened once with its
password into a sealed-ready PEM bundle; anything wrong is one refusal in fixed words; a fresh .p12 for the install."""

from __future__ import annotations

import pytest
from cert_helpers import HOLDER, ISSUER, P12_PASSWORD, make_p12, make_p12_no_cert
from cryptography.hazmat.primitives.serialization import pkcs12

from roost.constants import CERT_NSS_NICKNAME, VAULT_CERT_FILE_MAX_BYTES
from roost.vault.cert_file import CertificateRefused, normalise_cert_site, open_certificate, repack


def test_a_good_file_opens_into_holder_issuer_expiry_and_a_pem_bundle():
    opened = open_certificate(make_p12(), P12_PASSWORD)
    assert (opened.holder, opened.issuer) == (HOLDER, ISSUER)
    assert opened.not_after.endswith("+00:00") and opened.not_after[:4].isdigit()
    assert "BEGIN PRIVATE KEY" in opened.bundle and opened.bundle.count("BEGIN CERTIFICATE") == 2
    assert "PRIVATE KEY" not in repr(opened) and P12_PASSWORD not in repr(opened)


@pytest.mark.parametrize("data, password", [
    (make_p12(), "wrong-password"),
    (b"not a pkcs12 file at all", P12_PASSWORD),
    (b"", P12_PASSWORD),
    (make_p12(with_key=False), P12_PASSWORD),
    (make_p12_no_cert(), P12_PASSWORD),
    (make_p12(days=-1), P12_PASSWORD),
    (b"x" * (VAULT_CERT_FILE_MAX_BYTES + 1), P12_PASSWORD),
], ids=["wrong-password", "not-p12", "empty", "no-key", "no-cert", "expired", "too-big"])
def test_anything_wrong_is_one_refusal_that_never_echoes(data, password):
    with pytest.raises(CertificateRefused) as refused:
        open_certificate(data, password)
    text = str(refused.value) + repr(refused.value)
    assert password not in text and "not a pkcs12" not in text
    assert refused.value.__cause__ is None
    assert refused.value.__context__ is None or refused.value.__suppress_context__


def test_repack_makes_a_fresh_p12_under_a_one_time_password():
    bundle = open_certificate(make_p12(), P12_PASSWORD).bundle
    data, one_time = repack(bundle)
    second_data, second = repack(bundle)
    assert one_time != second and len(one_time) >= 24 and one_time != P12_PASSWORD
    loaded = pkcs12.load_pkcs12(data, one_time.encode())
    assert loaded.key is not None and loaded.cert is not None
    assert loaded.cert.friendly_name == CERT_NSS_NICKNAME.encode()
    assert len(loaded.additional_certs) == 1
    with pytest.raises(ValueError):
        pkcs12.load_pkcs12(second_data, one_time.encode())


def test_repack_refuses_a_broken_bundle():
    with pytest.raises(CertificateRefused):
        repack("not a pem")


@pytest.mark.parametrize("text, site", [
    ("gob.es", "gob.es"), ("https://Sede.DGT.gob.es/path", "sede.dgt.gob.es"), ("seg-social.es", "seg-social.es"),
    ("www.agenciatributaria.gob.es", "agenciatributaria.gob.es"),
    ("es", ""), ("localhost", ""), ("*.gob.es", ""), ("10.0.0.1", ""), ("", ""), ("not a site", ""),
    ("gob.123", ""),
])
def test_a_use_on_site_is_a_host_of_two_labels_or_more(text, site):
    assert normalise_cert_site(text) == site
