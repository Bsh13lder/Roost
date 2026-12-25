"""The phones that may come in through the door (docs/plans/2026-12-11-roost-phone-relay.md):

- ``GET /api/door``: whether the relay is set up, its address, and the signed-in user's own phones.
- ``POST /api/door/devices``: add a phone. Its certificate (a PKCS#12 file, base64) and password are in this one
  answer (``Cache-Control: no-store``) and nowhere else: never logged, never written on the Mac. A relay set up
  after the gateway started is 409 "Restart Roost…": the gateway reads its allowed origins once.
- ``DELETE /api/door/devices/{id}``: remove one of your phones; another user's or a missing id is 404.

No id or label is taken from the request: the id is Roost's own and the label is fixed text with the local date.
The list never shows a fingerprint. The file work and the key making block, so they run in a thread, and one lock
keeps a count and its add together.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from roost.constants import DOOR_DEVICES_MAX
from roost.door.certs import IssuedCert, issue_device_cert
from roost.door.devices import Device, DeviceList
from roost.door.paths import DoorError, DoorPaths, RelayConfig, read_relay, relay_origin
from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.timezones import local_tz

logger = logging.getLogger(__name__)

door_router = APIRouter(tags=["door"])

NO_RELAY = "The phone relay isn't set up on this Mac yet."
RESTART_NEEDED = "Restart Roost to finish the relay setup."
_NO_STORE = "no-store"
TOO_MANY = f"This account already has {DOOR_DEVICES_MAX} phones. Remove one first."
LIST_UNREADABLE = "Roost couldn't read its phone list. Try again in a moment."
NO_CERTIFICATE = "Roost couldn't make this phone's certificate. Run the relay setup again."
NOT_FOUND = "Phone not found."
_LABEL_PREFIX = "Phone"
# Fixed English month names: the label never depends on the process locale.
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class DeviceOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: str
    created_at: str


class DoorOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    configured: bool
    relay_url: str | None
    devices: tuple[DeviceOut, ...]


class NewDeviceOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: str
    p12: str
    password: str
    ca_pem: str
    relay_url: str


class _TooMany(Exception):
    """The account is at ``DOOR_DEVICES_MAX``."""


class _NoCertificate(Exception):
    """The CA could not sign a phone's certificate (its files are missing or broken)."""


def _paths(request: Request) -> DoorPaths:
    return request.app.state.door_paths


def _lock(request: Request) -> asyncio.Lock:
    return request.app.state.door_lock


def _relay(paths: DoorPaths) -> RelayConfig | None:
    """The relay, or None when it isn't set up; a broken file counts as not set up and is logged."""
    try:
        return read_relay(paths)
    except (DoorError, OSError):
        logger.warning("door: the relay's settings file can't be read; treating the relay as not set up")
        return None


def _label(now: datetime) -> str:
    return f"{_LABEL_PREFIX} · {now.day} {_MONTHS[now.month - 1]}"


def _own(paths: DoorPaths, user_id: str) -> tuple[Device, ...]:
    return tuple(device for device in DeviceList.load(paths) if device.user_id == user_id)


def _read_door(paths: DoorPaths, user_id: str) -> DoorOut:
    relay = _relay(paths)
    devices = tuple(DeviceOut(id=d.id, label=d.label, created_at=d.created_at) for d in _own(paths, user_id))
    return DoorOut(configured=relay is not None, relay_url=relay_origin(relay) if relay else None, devices=devices)


def _add_device(paths: DoorPaths, user_id: str) -> tuple[Device, IssuedCert]:
    """Count, sign and store one phone. Raises ``_TooMany``, ``_NoCertificate`` or ``DoorError`` (the list)."""
    if len(_own(paths, user_id)) >= DOOR_DEVICES_MAX:
        raise _TooMany()
    device_id = uuid4().hex
    try:
        issued = issue_device_cert(paths, device_id)
    except DoorError as exc:
        raise _NoCertificate() from exc
    now = datetime.now(UTC).replace(microsecond=0)
    device = Device(id=device_id, user_id=user_id, label=_label(now.astimezone(local_tz())),
                    fingerprint=issued.fingerprint, created_at=now.isoformat())
    DeviceList.add(paths, device)
    return device, issued


def _list_unreadable(exc: Exception) -> HTTPException:
    logger.warning("door: the phone list can't be read or written (%s)", type(exc).__name__)
    return HTTPException(status_code=503, detail=LIST_UNREADABLE)


@door_router.get("/api/door")
async def read_door(request: Request, user: CurrentUser) -> DoorOut:
    try:
        return await asyncio.to_thread(_read_door, _paths(request), user.id)
    except (DoorError, OSError) as exc:
        raise _list_unreadable(exc) from None


@door_router.post("/api/door/devices", status_code=201, dependencies=[RequireOrigin])
async def add_device(request: Request, response: Response, user: CurrentUser) -> NewDeviceOut:
    paths = _paths(request)
    relay = await asyncio.to_thread(_relay, paths)
    if relay is None:
        raise HTTPException(status_code=409, detail=NO_RELAY)
    if relay_origin(relay) not in request.app.state.config.allowed_origins:
        # The gateway read its origins before this relay was set up: a phone added now could not write.
        raise HTTPException(status_code=409, detail=RESTART_NEEDED)
    try:
        async with _lock(request):
            device, issued = await asyncio.to_thread(_add_device, paths, user.id)
    except _TooMany:
        raise HTTPException(status_code=409, detail=TOO_MANY) from None
    except _NoCertificate:
        logger.warning("door: a phone's certificate could not be made; the CA's files are missing or broken")
        raise HTTPException(status_code=503, detail=NO_CERTIFICATE) from None
    except (DoorError, OSError) as exc:
        raise _list_unreadable(exc) from None
    response.headers["Cache-Control"] = _NO_STORE  # the certificate and its password, once
    return NewDeviceOut(
        id=device.id, label=device.label, p12=base64.b64encode(issued.p12).decode("ascii"),
        password=issued.password, ca_pem=issued.ca_pem, relay_url=relay_origin(relay),
    )


@door_router.delete("/api/door/devices/{device_id}", status_code=204, dependencies=[RequireOrigin])
async def remove_device(device_id: str, request: Request, user: CurrentUser) -> Response:
    try:
        async with _lock(request):
            removed = await asyncio.to_thread(DeviceList.remove, _paths(request), user.id, device_id)
    except (DoorError, OSError) as exc:
        raise _list_unreadable(exc) from None
    if not removed:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return Response(status_code=204)
