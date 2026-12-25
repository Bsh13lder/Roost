"""The gateway's seam to the keeper's certificate route (Vault: certificates, C4/C5): ``CertKeeper`` signs one
request per install or removal; the password and the file go only in the signed body; a 409 ``asleep`` is
``DeskAsleep`` and anything else that fails is ``DeskUnavailable`` naming only the status. ``FakeCertKeeper``
records calls for tests and never keeps or shows the password."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from roost.config import RoostConfig
from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.signing import sign
from roost.vault.cert_keeper import CertKeeper, FakeCertKeeper, make_cert_keeper

BOT = "00000000-0000-4000-8000-000000000001"
P12 = b"\x30\x82fake-p12"
PASSWORD = "one-time-Secret-Value-123"
PATH = f"/desks/{BOT}/computer/certificate"


@pytest.fixture
def config(tmp_path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "data", desks_dir=tmp_path / "desks",
                       keeper_secret="k" * 32)


class Keeper:
    def __init__(self, status: int = 200, detail: str | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.status, self.detail = status, detail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status == 200:
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(self.status, json={"detail": self.detail})


def _keeper(config, keeper: Keeper) -> CertKeeper:
    return CertKeeper(config, transport=httpx.MockTransport(keeper))


async def test_install_sends_one_signed_body_with_everything(config):
    keeper = Keeper()
    await _keeper(config, keeper).install_certificate(BOT, P12, PASSWORD, ("gob.es", "seg-social.es"),
                                                      "AC FNMT Usuarios", "GARCIA LOPEZ JUAN")
    [request] = keeper.requests
    assert (request.method, request.url.path) == ("POST", PATH)
    assert str(request.url).startswith("http://127.0.0.1:18801/")
    body = request.content
    assert json.loads(body) == {"verb": "install", "p12_b64": base64.b64encode(P12).decode(), "password": PASSWORD,
                                "patterns": ["gob.es", "seg-social.es"], "issuer_cn": "AC FNMT Usuarios",
                                "subject_cn": "GARCIA LOPEZ JUAN"}
    headers = request.headers
    assert headers["X-Roost-Sig"] == sign(config.keeper_secret, "POST", PATH, body, int(headers["X-Roost-Ts"]),
                                          headers["X-Roost-Nonce"])
    assert PASSWORD not in str(request.url) and PASSWORD not in " ".join(request.headers.values())


async def test_remove_sends_only_the_verb(config):
    keeper = Keeper()
    await _keeper(config, keeper).remove_certificate(BOT)
    assert json.loads(keeper.requests[0].content) == {"verb": "remove"}


async def test_asleep_is_desk_asleep(config):
    with pytest.raises(DeskAsleep):
        await _keeper(config, Keeper(409, "asleep")).install_certificate(BOT, P12, PASSWORD, ("gob.es",), "I", "S")


async def test_a_failure_is_desk_unavailable_with_the_status_only(config):
    with pytest.raises(DeskUnavailable) as raised:
        await _keeper(config, Keeper(500, "certificate failed")).install_certificate(
            BOT, P12, PASSWORD, ("gob.es",), "I", "S")
    assert "500" in str(raised.value) and PASSWORD not in str(raised.value)


async def test_an_unreachable_keeper_is_desk_unavailable(config):
    def refuse(request):
        raise httpx.ConnectError("refused")
    keeper = CertKeeper(config, transport=httpx.MockTransport(refuse))
    with pytest.raises(DeskUnavailable):
        await keeper.remove_certificate(BOT)


async def test_the_fake_records_calls_without_the_password():
    fake = FakeCertKeeper()
    await fake.install_certificate(BOT, P12, PASSWORD, ("gob.es",), "I", "S")
    assert fake.installed == {BOT: ("gob.es",)}
    await fake.remove_certificate(BOT)
    assert fake.installed == {}
    assert [c.verb for c in fake.calls] == ["install", "remove"]
    assert fake.calls[0].patterns == ("gob.es",) and fake.calls[0].p12_size == len(P12)
    for text in (repr(fake), repr(fake.calls), str(fake.calls)):
        assert PASSWORD not in text and "fake-p12" not in text


async def test_the_fake_can_fail_or_sleep():
    fake = FakeCertKeeper()
    fake.asleep = True
    with pytest.raises(DeskAsleep):
        await fake.install_certificate(BOT, P12, PASSWORD, ("gob.es",), "I", "S")
    await fake.remove_certificate(BOT)          # a removal stops the computer: asleep is no refusal
    fake.asleep, fake.fail = False, True
    with pytest.raises(DeskUnavailable):
        await fake.install_certificate(BOT, P12, PASSWORD, ("gob.es",), "I", "S")
    with pytest.raises(DeskUnavailable):
        await fake.remove_certificate(BOT)
    assert fake.installed == {}


def test_make_picks_the_fake_in_fake_desk_mode(config):
    from dataclasses import replace
    assert isinstance(make_cert_keeper(replace(config, desk_mode="fake")), FakeCertKeeper)
    assert isinstance(make_cert_keeper(replace(config, desk_mode="keeper")), CertKeeper)
