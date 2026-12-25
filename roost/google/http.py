"""``GoogleHttp``: the one way Roost's gateway talks to Google.

Only the fixed ``GOOGLE_HOSTS`` over https, never a host from a model's argument; no proxy or ``.netrc`` from the
environment, no redirects, ``GOOGLE_TIMEOUT_S``, and at most ``GOOGLE_RESPONSE_MAX_BYTES`` read. httpx's own error
messages can hold a URL or a form, so they are never shown or logged: the log keeps the exception's type name and
every failure is one plain sentence (``GoogleRefused``)."""

from __future__ import annotations

import logging
from typing import Any, Mapping

import httpx

from roost.constants import GOOGLE_HOSTS, GOOGLE_RESPONSE_MAX_BYTES, GOOGLE_TIMEOUT_S
from roost.google.models import GoogleRefused

logger = logging.getLogger(__name__)

NOT_GOOGLE = "Roost only talks to Google's own addresses."
UNREACHABLE = "Roost couldn't reach Google. Try again in a moment."
TOO_LARGE = "Google's answer was too large for Roost to read."
_DROPPED_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})


def _url(host: str, path: str) -> str:
    if host not in GOOGLE_HOSTS or not path.startswith("/") or path.startswith("//"):
        raise GoogleRefused(NOT_GOOGLE)
    return f"https://{host}{path}"


class GoogleHttp:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def post_form(self, host: str, path: str, data: Mapping[str, str]) -> httpx.Response:
        """A form post with no bearer token (the token, revoke and sign-in exchanges)."""
        return await self._send("POST", _url(host, path), data=dict(data))

    async def request(self, method: str, host: str, path: str, *, token: str, params: Mapping[str, Any] | None = None,
                      json: Any = None, content: bytes | None = None,
                      headers: Mapping[str, str] | None = None,
                      max_bytes: int | None = None) -> httpx.Response:
        """One call with the account's access token; ``max_bytes`` raises the cap for one call (an attachment)."""
        sent = {**(headers or {}), "Authorization": f"Bearer {token}"}
        return await self._send(method, _url(host, path), max_bytes, params=params, json=json, content=content,
                                headers=sent)

    async def _send(self, method: str, url: str, max_bytes: int | None = None, **kwargs: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(transport=self._transport, trust_env=False, follow_redirects=False,
                                         timeout=GOOGLE_TIMEOUT_S) as client:
                request = client.build_request(method, url, **kwargs)
                response = await client.send(request, stream=True)
                try:
                    raw = await _read_capped(response, max_bytes or GOOGLE_RESPONSE_MAX_BYTES)
                finally:
                    await response.aclose()
        except httpx.HTTPError as exc:
            logger.warning("A Google request failed: %s", type(exc).__name__)
            raise GoogleRefused(UNREACHABLE) from None
        headers = [(k, v) for k, v in response.headers.items() if k.lower() not in _DROPPED_HEADERS]
        return httpx.Response(response.status_code, headers=headers, content=raw, request=request)


async def _read_capped(response: httpx.Response, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > max_bytes:
            logger.warning("A Google answer passed %d bytes and was dropped", max_bytes)
            raise GoogleRefused(TOO_LARGE)
        chunks.append(chunk)
    return b"".join(chunks)


_ERROR_CODE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz_")
_ERROR_CODE_MAX = 40


def answer_json(response: httpx.Response) -> dict[str, Any]:
    """Google's JSON object, or ``{}`` for anything else (never raises)."""
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def error_code(response: httpx.Response) -> str:
    """Google's short ``error`` code (``invalid_grant``), safe to log; anything else is ``unknown``. Google's
    ``error_description`` and the rest of the body are never read here, so nothing they echo reaches a log."""
    code = answer_json(response).get("error")
    if isinstance(code, dict):      # the APIs nest it: {"error": {"status": "PERMISSION_DENIED"}}
        code = str(code.get("status", "")).lower()
    if isinstance(code, str) and 0 < len(code) <= _ERROR_CODE_MAX and set(code) <= _ERROR_CODE_CHARS:
        return code
    return "unknown"
