"""The keeper's certificate route: ``POST /desks/{bot_id}/computer/certificate`` (Vault: certificates,
docs/plans/2026-12-03-roost-vault-certificates.md C4, C5).

The gateway sends it only after the owner's Yes on the certificate's Ask card (install) and when that install
ends (remove). The body is strict (``extra="forbid"``): ``install`` carries the re-packed ``.p12`` (base64), its
one-time password, the Use on sites and the issuer and holder names; ``remove`` carries nothing else. The keeper
turns each step into one fixed argv, ``docker exec -i --user <uid> roost-computer-<id> /usr/local/bin/roost-cert
<verb>``, with no shell, and puts every secret on that process's stdin only: never in an argv, a log or the
audit. ``nss-install`` runs as the computer's own user (uid 10002, HOME=/home/comp), ``policy-set`` as root.
roost-cert checks everything again inside the computer.

Security review (2026-12-03): the bot's own programs on its full computer run as that same uid 10002, so the
computer it may have touched must never hold the key.

- ``install`` first **stops and starts the computer** through the keeper's ``ComputerManager`` (its own methods,
  so its state, tokens and tickets stay right): a fresh home tmpfs with no NSS database, and none of the bot's
  processes left to watch, copy or race the import. A paused computer is stopped the same way (``docker stop``
  of a frozen container kills it after its grace). Brave is not running then: it starts on the next DevTools
  bytes and reads the database and the policy. Any failure after the start stops the computer again, so nothing
  half-imported stays.
- ``remove`` runs ``nss-clear`` and ``policy-clear`` on a running computer as belt and braces (their failure is
  ignored), then **stops the computer**: the tmpfs goes, with the database, any copy of it, the scratch folder and
  the policy. A paused computer is stopped with no exec; a stopped or absent one has nothing left to remove.

Refusals: unsigned 401, a bad id 400, a bad body 422 (its errors never carry the input), an install on a computer
that is stopped or absent 409 ``asleep`` (never wakes one), anything else 500 ``certificate failed``. The audit
gets only ``computer_certificate``, the bot id, the verb, a result word and the number of sites.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from roost.constants import (
    CERT_KEEPER_TIMEOUT_S, COMPUTER_UID, VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_PASSWORD_MAX_CHARS,
    VAULT_CERT_SITES_MAX,
)
from roost.keeper.auth import require_signed_body
from roost.keeper.computers import ComputerControlError, ComputerManager, ComputerStartError, container_name
from roost.keeper.networks import NetworkError
from roost.keeper.workspaces import _RunOutcome

logger = logging.getLogger(__name__)

CERT_BIN = "/usr/local/bin/roost-cert"
_AUDIT_ACTION = "computer_certificate"
_FAILED = "certificate failed"
_COMP_USER = f"{COMPUTER_UID}:{COMPUTER_UID}"
_COMP_HOME = "HOME=/home/comp"
_ROOT = "0:0"
_OUTPUT_MAX_BYTES = 4096
_NAME_MAX_CHARS = 256                                     # a certificate's issuer or holder CN
_P12_B64_MAX_CHARS = (VAULT_CERT_FILE_MAX_BYTES + 2) // 3 * 4
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SITE = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_BAD_SITE = "not an allowed site"
_INSTALL_FIELDS = ("p12_b64", "password", "patterns", "issuer_cn", "subject_cn")
_AWAKE = ("running", "paused")                            # a computer an install restarts and a removal stops
_RESTART_FAILED = (ComputerControlError, ComputerStartError, NetworkError)
_VERB_USERS = {"nss-install": _COMP_USER, "nss-clear": _COMP_USER, "policy-set": _ROOT, "policy-clear": _ROOT}

CertVerb = Literal["install", "remove"]


def valid_site(site: str) -> bool:
    """Two or more labels of [a-z0-9-], a top label with a letter (the rule roost-cert applies again)."""
    return len(site) <= 253 and bool(_SITE.fullmatch(site)) and any(c.isalpha() for c in site.rsplit(".", 1)[1])


class CertBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    verb: CertVerb
    p12_b64: str | None = Field(default=None, min_length=1, max_length=_P12_B64_MAX_CHARS, repr=False)
    password: str | None = Field(default=None, min_length=1, max_length=VAULT_CERT_PASSWORD_MAX_CHARS, repr=False)
    patterns: list[str] | None = Field(default=None, min_length=1, max_length=VAULT_CERT_SITES_MAX)
    issuer_cn: str | None = Field(default=None, min_length=1, max_length=_NAME_MAX_CHARS, repr=False)
    subject_cn: str | None = Field(default=None, min_length=1, max_length=_NAME_MAX_CHARS, repr=False)

    @field_validator("patterns")
    @classmethod
    def _sites(cls, patterns: list[str] | None) -> list[str] | None:
        if patterns is not None and (len(set(patterns)) != len(patterns) or not all(map(valid_site, patterns))):
            raise ValueError(_BAD_SITE)
        return patterns

    @model_validator(mode="after")
    def _fields_for_the_verb(self) -> "CertBody":
        given = [getattr(self, name) is not None for name in _INSTALL_FIELDS]
        if (self.verb == "install" and not all(given)) or (self.verb == "remove" and any(given)):
            raise ValueError("these fields do not fit this verb")
        return self

    def site_count(self) -> int:
        return len(self.patterns or ())


def build_cert_argv(bot_id: str, verb: str) -> list[str]:
    """The one argv for a roost-cert verb, as the user that verb must run as. A bot id that is not a UUID4, or an
    unknown verb, raises ``ValueError``."""
    user = _VERB_USERS.get(verb)
    if user is None:
        raise ValueError("unknown roost-cert verb")
    env = ["-e", _COMP_HOME] if user == _COMP_USER else []
    return ["docker", "exec", "-i", "--user", user, *env, container_name(bot_id), CERT_BIN, verb]


CertRunner = Callable[[Sequence[str], bytes, float], Awaitable[_RunOutcome]]
Step = Callable[[str, bytes], Awaitable[bool]]          # one roost-cert verb with its stdin; True when it exited 0


async def run_cert(argv: Sequence[str], stdin: bytes, timeout_s: float) -> _RunOutcome:
    """Run ``argv`` with no shell, ``stdin`` written to it, bounded by ``timeout_s`` (killed after); output capped."""
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(input=stdin), timeout=timeout_s)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()
        return _RunOutcome(returncode=-1, stdout=b"", stderr=b"", timed_out=True)
    return _RunOutcome(returncode=proc.returncode or 0, stdout=stdout[:_OUTPUT_MAX_BYTES],
                       stderr=stderr[:_OUTPUT_MAX_BYTES], timed_out=False)


def _parse_body(body: bytes) -> CertBody:
    try:
        return CertBody.model_validate_json(body or b"{}")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_input=False, include_url=False,
                                                               include_context=False)) from exc


def _install_stdin(parsed: CertBody) -> tuple[bytes, bytes]:
    nss = json.dumps({"p12_b64": parsed.p12_b64, "password": parsed.password}).encode()
    policy = json.dumps({"patterns": parsed.patterns, "issuer_cn": parsed.issuer_cn,
                         "subject_cn": parsed.subject_cn}).encode()
    return nss, policy


def _cert_steps(app: FastAPI, bot_id: str) -> Step:
    async def step(verb: str, stdin: bytes) -> bool:
        """One roost-cert call; True when it exited 0. Its output is never read or logged."""
        try:
            outcome = await app.state.cert_runner(build_cert_argv(bot_id, verb), stdin, CERT_KEEPER_TIMEOUT_S)
        except OSError:
            logger.error("roost-cert %s for bot %s could not run", verb, bot_id)
            return False
        if outcome.timed_out or outcome.returncode != 0:
            logger.warning("roost-cert %s for bot %s failed (exit %s)", verb, bot_id, outcome.returncode)
            return False
        return True

    return step


async def _import(step: Step, parsed: CertBody) -> bool:
    nss_in, policy_in = _install_stdin(parsed)
    if not await step("nss-install", nss_in):
        return False
    if await step("policy-set", policy_in):
        return True
    await step("nss-clear", b"")          # no policy: the imported key does not stay behind
    return False


async def _stop(manager: ComputerManager, bot_id: str) -> bool:
    """Stop the computer through its manager (the tmpfs goes); False when Docker refused."""
    try:
        await manager.stop(bot_id)
    except ComputerControlError:
        logger.error("the computer of bot %s did not stop for its certificate", bot_id)
        return False
    return True


async def _install(manager: ComputerManager, step: Step, bot_id: str, parsed: CertBody) -> bool:
    """A fresh computer, then the import; anything that fails after the start stops it again."""
    try:
        await manager.stop(bot_id)
        await manager.start(bot_id)
    except _RESTART_FAILED as exc:
        logger.error("the computer of bot %s did not restart for its certificate: %s", bot_id, type(exc).__name__)
        return False
    if await _import(step, parsed):
        return True
    await _stop(manager, bot_id)
    return False


async def _remove(manager: ComputerManager, step: Step, bot_id: str) -> bool:
    """Clear what can be cleared, then stop: the stop is what counts."""
    if manager.state(bot_id) == "running":
        await step("nss-clear", b"")
        await step("policy-clear", b"")
    if manager.state(bot_id) not in _AWAKE:
        return True
    return await _stop(manager, bot_id)


def cert_routes(app: FastAPI) -> APIRouter:
    router = APIRouter()
    app.state.cert_runner = run_cert

    @router.post("/desks/{bot_id}/computer/certificate")
    async def computer_certificate(bot_id: str, body: bytes = Depends(require_signed_body)):
        try:
            container_name(bot_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="bot_id must be a UUID4") from exc
        parsed = _parse_body(body)
        audit = lambda word: app.state.audit.record(  # noqa: E731
            _AUDIT_ACTION, bot_id, word, verb=parsed.verb, size=parsed.site_count())
        manager = app.state.computers
        if parsed.verb == "install" and manager.state(bot_id) not in _AWAKE:
            audit("asleep")
            raise HTTPException(status_code=409, detail="asleep")
        step = _cert_steps(app, bot_id)
        done = await (_install(manager, step, bot_id, parsed) if parsed.verb == "install"
                      else _remove(manager, step, bot_id))
        audit("ok" if done else "error")
        if not done:
            raise HTTPException(status_code=500, detail=_FAILED)
        return {"ok": True}

    return router
