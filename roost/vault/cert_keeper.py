"""The gateway's seam to the keeper's certificate route (``POST /desks/{id}/computer/certificate``; Vault:
certificates, docs/plans/2026-12-03-roost-vault-certificates.md C4, C5).

``CertKeeper`` sends one signed request per install or removal, built like ``roost/apps/keeper.py``'s: the
re-packed ``.p12`` (base64) and its one-time password travel only in the signed body over 127.0.0.1, never in the
address, a header, a log line or an error. The keeper restarts the computer before an install and stops it for a
removal (security review, 2026-12-03), so no browser restart is left for the gateway to do. A 409 ``asleep`` (an
install on a stopped computer) raises ``DeskAsleep``; an unreachable keeper or any other answer raises
``DeskUnavailable``, whose text carries the status only. ``FakeCertKeeper`` keeps what each
bot's computer holds in memory for fake-desk mode and tests, and never keeps the password or the file's bytes.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from roost.config import RoostConfig
from roost.constants import CERT_KEEPER_TIMEOUT_S, COMPUTER_BOOT_TIMEOUT_S, COMPUTER_DOCKER_CALL_TIMEOUT_S
from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.signing import signed_headers

ASLEEP = "asleep"
# An install stops the computer, starts it (a listing, a docker start and the boot wait), runs at most three
# roost-cert calls (import, policy, and a clear when the policy fails) and may stop it again; the request waits
# for all of them plus a little.
_KEEPER_STEPS_MAX = 3
_DOCKER_CALLS_MAX = 4
_REQUEST_GRACE_S = 5.0
_REQUEST_TIMEOUT_S = (_KEEPER_STEPS_MAX * CERT_KEEPER_TIMEOUT_S + COMPUTER_BOOT_TIMEOUT_S
                      + _DOCKER_CALLS_MAX * COMPUTER_DOCKER_CALL_TIMEOUT_S + _REQUEST_GRACE_S)


class CertKeeperLike(Protocol):
    async def install_certificate(self, bot_id: str, p12: bytes, password: str, patterns: tuple[str, ...],
                                  issuer_cn: str, subject_cn: str) -> None: ...
    async def remove_certificate(self, bot_id: str) -> None: ...


class CertKeeper:
    def __init__(self, config: RoostConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._config = config
        self._transport = transport

    def __repr__(self) -> str:
        return "CertKeeper()"

    async def install_certificate(self, bot_id: str, p12: bytes, password: str, patterns: tuple[str, ...],
                                  issuer_cn: str, subject_cn: str) -> None:
        """Put the certificate and its auto-select policy in this bot's computer, which the keeper first restarts
        fresh; Brave starts on the next DevTools call and reads them."""
        await self._post(bot_id, {
            "verb": "install", "p12_b64": base64.b64encode(p12).decode("ascii"), "password": password,
            "patterns": list(patterns), "issuer_cn": issuer_cn, "subject_cn": subject_cn,
        })

    async def remove_certificate(self, bot_id: str) -> None:
        """Stop this bot's computer (its tmpfs goes, with the NSS database and the policy); the next page call
        starts it again."""
        await self._post(bot_id, {"verb": "remove"})

    async def _post(self, bot_id: str, payload: dict[str, Any]) -> None:
        path = f"/desks/{bot_id}/computer/certificate"
        body = json.dumps(payload).encode()
        headers = {**signed_headers(self._config.keeper_secret, "POST", path, body),
                   "content-type": "application/json"}
        verb = payload["verb"]
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=_REQUEST_TIMEOUT_S) as client:
                response = await client.post(f"{self._config.keeper_url}{path}", content=body, headers=headers)
        except httpx.TransportError as exc:
            raise DeskUnavailable(f"keeper unreachable for certificate: {type(exc).__name__}") from None
        if response.is_success:
            return
        if response.status_code == 409 and _detail(response) == ASLEEP:
            raise DeskAsleep(f"the computer of bot {bot_id} is asleep")
        raise DeskUnavailable(f"keeper returned {response.status_code} for certificate {verb}")


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    return detail if isinstance(detail, str) else ""


@dataclass(frozen=True)
class CertCall:
    """One call the fake saw: never the password or the file, only its size."""

    verb: str
    bot_id: str
    patterns: tuple[str, ...] = ()
    issuer_cn: str = ""
    subject_cn: str = ""
    p12_size: int = 0


class FakeCertKeeper:
    """In memory: the sites each bot's computer has a certificate for. ``fail`` and ``asleep`` script refusals
    (the real keeper answers ``asleep`` to an install only, never to a removal)."""

    def __init__(self) -> None:
        self.installed: dict[str, tuple[str, ...]] = {}
        self.calls: tuple[CertCall, ...] = ()
        self.fail = False
        self.asleep = False

    def __repr__(self) -> str:
        return f"FakeCertKeeper(installed={self.installed!r}, calls={len(self.calls)})"

    def _check(self, bot_id: str) -> None:
        if self.asleep:
            raise DeskAsleep(f"the computer of bot {bot_id} is asleep")
        if self.fail:
            raise DeskUnavailable("fake keeper failed certificate")

    async def install_certificate(self, bot_id: str, p12: bytes, password: str, patterns: tuple[str, ...],
                                  issuer_cn: str, subject_cn: str) -> None:
        self.calls = (*self.calls, CertCall("install", bot_id, tuple(patterns), issuer_cn, subject_cn, len(p12)))
        self._check(bot_id)
        self.installed = {**self.installed, bot_id: tuple(patterns)}

    async def remove_certificate(self, bot_id: str) -> None:
        self.calls = (*self.calls, CertCall("remove", bot_id))
        if self.fail:
            raise DeskUnavailable("fake keeper failed certificate")
        self.installed = {k: v for k, v in self.installed.items() if k != bot_id}


def make_cert_keeper(config: RoostConfig) -> CertKeeperLike:
    """The fake in fake-desk mode (tests, E2E), the keeper otherwise."""
    return FakeCertKeeper() if config.desk_mode == "fake" else CertKeeper(config)
