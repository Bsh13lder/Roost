"""Vault: certificates over HTTP (docs/plans/2026-12-03-roost-vault-certificates.md C1, C2, Contract): add one with
its file and password, list it with no key or password, change its label and sites, delete it; a refusal never
echoes what was sent; another user's certificate is a 404."""

from __future__ import annotations

import base64
import logging

import httpx
import pytest
from cert_helpers import HOLDER, ISSUER, P12_PASSWORD, make_p12
from fastapi.testclient import TestClient

from roost.config import load_config
from roost.constants import VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_SITES_MAX, VAULT_CERTS_MAX
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
PATH = "/api/vault/certificates"
FILE_B64 = base64.b64encode(make_p12()).decode()
ROW_KEYS = {"id", "label", "holder", "issuer", "sites", "not_after", "created_at", "last_used_at"}


def _client() -> TestClient:
    c = TestClient(create_app())
    assert c.post("/api/auth/register", json={"username": "alice", "password": "pw-123456"}, headers=ORIGIN).status_code == 201
    return c


def _add(c: TestClient, **fields) -> httpx.Response:
    body = {"file_b64": FILE_B64, "password": P12_PASSWORD, "label": "My FNMT",
            "sites": ["https://www.Gob.es/", "seg-social.es", "gob.es"], **fields}
    return c.post(PATH, json=body, headers=ORIGIN)


def _no_secret(text: str) -> None:
    assert P12_PASSWORD not in text and "PRIVATE KEY" not in text and FILE_B64[:40] not in text


def test_add_list_patch_delete_and_never_a_key_or_password(caplog):
    caplog.set_level(logging.DEBUG)
    c = _client()
    added = _add(c)
    assert added.status_code == 201, added.text
    row = added.json()
    assert set(row) == ROW_KEYS
    assert (row["label"], row["holder"], row["issuer"]) == ("My FNMT", HOLDER, ISSUER)
    assert row["sites"] == ["gob.es", "seg-social.es"]
    listed = c.get(PATH)
    assert [r["id"] for r in listed.json()] == [row["id"]]
    patched = c.patch(f"{PATH}/{row['id']}", json={"label": "Work", "sites": ["sede.dgt.gob.es"]}, headers=ORIGIN)
    assert patched.status_code == 200 and (patched.json()["label"], patched.json()["sites"]) == (
        "Work", ["sede.dgt.gob.es"])
    assert c.patch(f"{PATH}/{row['id']}", json={"label": "Only label"}, headers=ORIGIN).json()["sites"] == [
        "sede.dgt.gob.es"]
    for text in (added.text, listed.text, patched.text, caplog.text):
        _no_secret(text)
    assert c.delete(f"{PATH}/{row['id']}", headers=ORIGIN).status_code == 204
    assert c.get(PATH).json() == []


@pytest.mark.parametrize("fields", [
    {"password": "wrong-one"},
    {"file_b64": base64.b64encode(b"not a certificate").decode()},
    {"file_b64": base64.b64encode(make_p12(days=-1)).decode()},
    {"file_b64": base64.b64encode(make_p12(with_key=False)).decode()},
    {"file_b64": "!!not base64!!"},
    {"file_b64": base64.b64encode(b"x" * (VAULT_CERT_FILE_MAX_BYTES + 1)).decode()},
    {"file_b64": ""},
    {"password": ""}, {"password": "p" * 300}, {"label": ""}, {"label": "l" * 200}, {"label": 5},
    {"sites": []}, {"sites": ["es"]}, {"sites": ["*.gob.es"]}, {"sites": ["gob.es", "not a site"]},
    {"sites": [f"s{n}.gob.es" for n in range(VAULT_CERT_SITES_MAX + 1)]}, {"sites": "gob.es"},
    {"extra": 1},
], ids=lambda f: next(iter(f)))
def test_a_bad_body_is_refused_without_echoing_it(fields):
    c = _client()
    refused = _add(c, **fields)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "That file or password didn't work."
    _no_secret(refused.text)
    assert "wrong-one" not in refused.text and "not a site" not in refused.text
    assert c.get(PATH).json() == []


def test_a_body_that_is_not_json_is_refused():
    c = _client()
    refused = c.post(PATH, content=b"{nope", headers={**ORIGIN, "content-type": "application/json"})
    assert refused.status_code == 422


@pytest.mark.parametrize("body", [{}, {"label": ""}, {"sites": []}, {"sites": ["es"]}, {"bundle": "x"}])
def test_a_bad_patch_is_refused(body):
    c = _client()
    row = _add(c).json()
    refused = c.patch(f"{PATH}/{row['id']}", json=body, headers=ORIGIN)
    assert refused.status_code == 422
    assert c.get(PATH).json()[0]["label"] == "My FNMT"


def test_a_missing_origin_is_refused():
    c = _client()
    body = {"file_b64": FILE_B64, "password": P12_PASSWORD, "label": "x", "sites": ["gob.es"]}
    assert c.post(PATH, json=body).status_code in (401, 403)


def test_a_full_vault_is_409(monkeypatch):
    monkeypatch.setattr("roost.vault.certificates.VAULT_CERTS_MAX", 1)
    c = _client()
    assert _add(c).status_code == 201
    full = _add(c)
    assert full.status_code == 409 and VAULT_CERTS_MAX > 1
    _no_secret(full.text)


async def test_another_users_certificate_is_404():
    app = create_app()
    cfg = load_config()
    await init_db(cfg)
    for name in ("alice", "bob"):
        await register_user(cfg, name, "pw-123456")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://roost.test") as alice, \
            httpx.AsyncClient(transport=transport, base_url="http://roost.test") as bob:
        for client, name in ((alice, "alice"), (bob, "bob")):
            await client.post("/api/auth/login", json={"username": name, "password": "pw-123456"}, headers=ORIGIN)
        body = {"file_b64": FILE_B64, "password": P12_PASSWORD, "label": "x", "sites": ["gob.es"]}
        row = (await alice.post(PATH, json=body, headers=ORIGIN)).json()
        assert (await bob.get(PATH)).json() == []
        assert (await bob.patch(f"{PATH}/{row['id']}", json={"label": "y"}, headers=ORIGIN)).status_code == 404
        assert (await bob.delete(f"{PATH}/{row['id']}", headers=ORIGIN)).status_code == 404
        assert len((await alice.get(PATH)).json()) == 1
