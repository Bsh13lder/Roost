"""Google Drive's REST calls on the fixed host, and the one "Roost" folder every Drive tool works under.

Drive v3 with ``drive.file``: Roost sees only the files it made (or was given). Every path is built here from an id
checked against ``DRIVE_ID_RE``; every name in a ``q`` is escaped (``q_text``); a 404 is ``NoSuchDriveFile`` and any
other failure one plain sentence. Only the status and Google's short error code are logged, never a body or a name.

``RoostFolders`` keeps each account's Roost folder id in memory; with none kept it is found again by its name and
``appProperties.roost=1`` at the top of the Drive, and made when there is none. A folder path ("Lawyer / 2026") is
checked by ``folder_parts`` before anything is asked of Google."""

from __future__ import annotations

import json
import logging
import posixpath
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator, Mapping

from roost.constants import (
    DRIVE_FILES_PATH, DRIVE_FOLDER_DEPTH_MAX, DRIVE_FOLDER_MIME, DRIVE_FOLDER_PART_MAX, DRIVE_FREE_NAME_MAX,
    DRIVE_HOST, DRIVE_ID_RE, DRIVE_LIST_MAX, DRIVE_PATH_SEP, DRIVE_READ_RESPONSE_MAX_BYTES, DRIVE_ROOT_NAME,
    DRIVE_ROOT_PROPERTY, DRIVE_ROOT_PROPERTY_VALUE, DRIVE_UPLOAD_PATH,
)
from roost.google import texts
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.models import GoogleRefused

logger = logging.getLogger(__name__)
_DRIVE_ID = re.compile(DRIVE_ID_RE)
_FIELDS = "id,name,mimeType,size,modifiedTime,parents"
_LIST_FIELDS = f"files({_FIELDS})"
_BAD_PART = re.compile(r"[\\\x00-\x1f\x7f]")
ROOT_WHERE = f"Google Drive{DRIVE_PATH_SEP}{DRIVE_ROOT_NAME}"


class NoSuchDriveFile(LookupError):
    """Drive knows no such file in this account (or Roost may not see it)."""


@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str
    mime: str
    size: int
    modified: datetime | None

    @property
    def is_folder(self) -> bool:
        return self.mime == DRIVE_FOLDER_MIME


def q_text(value: str) -> str:
    """``value`` inside a ``q``'s single quotes: backslashes and quotes escaped, so a name never ends the string."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def folder_parts(path: str | None) -> tuple[str, ...]:
    """The folder path's parts inside Roost ("Lawyer / 2026" → ("Lawyer", "2026")); ``()`` for Roost itself.
    Raises ``GoogleRefused`` with the plain sentence for an empty part, ``.`` or ``..``, a backslash or control
    character, a part over ``DRIVE_FOLDER_PART_MAX`` characters or more than ``DRIVE_FOLDER_DEPTH_MAX`` parts."""
    if path is None or not path.strip():
        return ()
    parts = tuple(part.strip() for part in path.strip().split("/"))
    bad = (len(parts) > DRIVE_FOLDER_DEPTH_MAX
           or any(not p or p in (".", "..") or len(p) > DRIVE_FOLDER_PART_MAX or _BAD_PART.search(p) for p in parts))
    if bad:
        raise GoogleRefused(texts.BAD_FOLDER.format(max=DRIVE_FOLDER_PART_MAX, depth=DRIVE_FOLDER_DEPTH_MAX))
    return parts


def where_text(parts: tuple[str, ...]) -> str:
    return DRIVE_PATH_SEP.join((ROOT_WHERE, *parts))


def free_names(name: str) -> Iterator[str]:
    """``name``, then "<stem> (2).<ext>" … "(DRIVE_FREE_NAME_MAX)"."""
    yield name
    stem, ext = posixpath.splitext(name)
    for n in range(2, DRIVE_FREE_NAME_MAX + 1):
        yield f"{stem} ({n}){ext}"


def _checked(file_id: str) -> str:
    if not _DRIVE_ID.fullmatch(file_id):
        raise NoSuchDriveFile(file_id)
    return file_id


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def file_of(item: Mapping[str, Any]) -> DriveFile | None:
    file_id, size = str(item.get("id", "")), str(item.get("size", "0"))
    if not _DRIVE_ID.fullmatch(file_id):
        return None
    return DriveFile(file_id, str(item.get("name", "")), str(item.get("mimeType", "")),
                     int(size) if size.isdigit() else 0, _when(item.get("modifiedTime")))


def _multipart(meta: Mapping[str, Any], mime: str, data: bytes) -> tuple[bytes, str]:
    boundary = f"roost-{secrets.token_hex(16)}"
    head = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\nContent-Transfer-Encoding: binary\r\n\r\n").encode()
    return head + data + f"\r\n--{boundary}--\r\n".encode(), f"multipart/related; boundary={boundary}"


class Drive:
    def __init__(self, http: GoogleHttp) -> None:
        self._http = http

    async def _call(self, method: str, path: str, token: str, *, unreachable: str = texts.DRIVE_UNREACHABLE,
                    **kwargs: Any) -> Any:
        response = await self._http.request(method, DRIVE_HOST, path, token=token, **kwargs)
        if response.status_code == 404:
            raise NoSuchDriveFile(path)
        if response.status_code != 200:
            logger.warning("Drive refused a call: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(unreachable)
        return response

    async def files(self, token: str, q: str, limit: int = DRIVE_LIST_MAX) -> tuple[DriveFile, ...]:
        params = {"q": q, "pageSize": limit, "fields": _LIST_FIELDS, "orderBy": "folder,name", "spaces": "drive"}
        found = answer_json(await self._call("GET", DRIVE_FILES_PATH, token, params=params)).get("files") or ()
        files = (file_of(item) for item in found if isinstance(item, Mapping))
        return tuple(f for f in files if f is not None)[:limit]

    async def child(self, token: str, parent: str, name: str, *, folder: bool) -> DriveFile | None:
        kind = "=" if folder else "!="
        q = (f"{q_text(_checked(parent))} in parents and name={q_text(name)} and "
             f"mimeType{kind}{q_text(DRIVE_FOLDER_MIME)} and trashed=false")
        found = await self.files(token, q, 1)
        return found[0] if found else None

    async def children(self, token: str, parent: str) -> tuple[DriveFile, ...]:
        return await self.files(token, f"{q_text(_checked(parent))} in parents and trashed=false",
                                DRIVE_LIST_MAX + 1)

    async def find_root(self, token: str) -> DriveFile | None:
        q = (f"name={q_text(DRIVE_ROOT_NAME)} and mimeType={q_text(DRIVE_FOLDER_MIME)} and appProperties has "
             f"{{ key={q_text(DRIVE_ROOT_PROPERTY)} and value={q_text(DRIVE_ROOT_PROPERTY_VALUE)} }} and "
             f"'root' in parents and trashed=false")
        found = await self.files(token, q, 1)
        return found[0] if found else None

    async def make_folder(self, token: str, name: str, parent: str, *, root: bool = False) -> DriveFile:
        meta: dict[str, Any] = {"name": name, "mimeType": DRIVE_FOLDER_MIME,
                                "parents": [parent if root else _checked(parent)]}
        if root:
            meta["appProperties"] = {DRIVE_ROOT_PROPERTY: DRIVE_ROOT_PROPERTY_VALUE}
        response = await self._call("POST", DRIVE_FILES_PATH, token, json=meta, params={"fields": _FIELDS},
                                    unreachable=texts.DRIVE_NOT_TAKEN)
        made = file_of(answer_json(response))
        if made is None:
            raise GoogleRefused(texts.DRIVE_NOT_TAKEN)
        return made

    async def meta(self, token: str, file_id: str) -> DriveFile:
        params = {"fields": _FIELDS}
        made = file_of(answer_json(await self._call("GET", f"{DRIVE_FILES_PATH}/{_checked(file_id)}", token,
                                                    params=params)))
        if made is None:
            raise NoSuchDriveFile(file_id)
        return made

    async def media(self, token: str, file_id: str) -> bytes:
        path = f"{DRIVE_FILES_PATH}/{_checked(file_id)}"
        response = await self._call("GET", path, token, params={"alt": "media"},
                                    max_bytes=DRIVE_READ_RESPONSE_MAX_BYTES)
        return response.content

    async def export(self, token: str, file_id: str, mime: str) -> bytes:
        path = f"{DRIVE_FILES_PATH}/{_checked(file_id)}/export"
        response = await self._call("GET", path, token, params={"mimeType": mime},
                                    max_bytes=DRIVE_READ_RESPONSE_MAX_BYTES)
        return response.content

    async def upload(self, token: str, parent: str, name: str, mime: str, data: bytes) -> DriveFile:
        meta = {"name": name, "mimeType": mime.split(";")[0].strip(), "parents": [_checked(parent)]}
        body, content_type = _multipart(meta, mime, data)
        response = await self._call("POST", DRIVE_UPLOAD_PATH, token, content=body,
                                    params={"uploadType": "multipart", "fields": _FIELDS},
                                    headers={"Content-Type": content_type}, unreachable=texts.DRIVE_NOT_TAKEN)
        made = file_of(answer_json(response))
        if made is None:
            raise GoogleRefused(texts.DRIVE_NOT_TAKEN)
        return made

    async def share(self, token: str, file_id: str, email: str, role: str) -> None:
        path = f"{DRIVE_FILES_PATH}/{_checked(file_id)}/permissions"
        await self._call("POST", path, token, json={"type": "user", "role": role, "emailAddress": email},
                         params={"sendNotificationEmail": "true"}, unreachable=texts.DRIVE_SHARE_NOT_TAKEN)


class RoostFolders:
    """Each account's Roost folder (its id kept in memory) and the folders inside it."""

    def __init__(self, drive: Drive) -> None:
        self._drive = drive
        self._roots: dict[str, str] = {}

    async def root(self, token: str, account_id: str) -> str:
        kept = self._roots.get(account_id)
        if kept is not None:
            return kept
        found = await self._drive.find_root(token)
        if found is None:
            found = await self._drive.make_folder(token, DRIVE_ROOT_NAME, "root", root=True)
        self._roots = {**self._roots, account_id: found.id}
        return found.id

    def forget(self, account_id: str) -> None:
        """The kept id went stale (the owner removed the folder): the next call finds or makes it again."""
        self._roots = {k: v for k, v in self._roots.items() if k != account_id}

    async def folder(self, token: str, account_id: str, parts: tuple[str, ...], *, make: bool) -> str | None:
        """The folder ``parts`` names inside Roost (made as needed when ``make``); ``None`` when it isn't there."""
        current = await self.root(token, account_id)
        for part in parts:
            found = await self._drive.child(token, current, part, folder=True)
            if found is None and not make:
                return None
            current = (found or await self._drive.make_folder(token, part, current)).id
        return current
