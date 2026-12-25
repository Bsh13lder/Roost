"""A small Google Drive for the scripted Google (``ROOST_GOOGLE=fake``) and the tests: files.list (a ``q`` of the
few clauses Roost writes), files.create (a folder, or a multipart upload), files.get (``alt=media`` too),
files.export and permissions.create, under ``www.googleapis.com``'s ``/drive/v3`` and ``/upload/drive/v3``. Every
file is an invented one; what the bots did is kept in the box's ``DriveState``."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from email.parser import BytesParser
from email.policy import HTTP
from typing import Any

import httpx

from roost.constants import DRIVE_FILES_PATH, DRIVE_FOLDER_MIME, DRIVE_UPLOAD_PATH

_QUOTED = r"'((?:[^'\\]|\\.)*)'"
_PARENT = re.compile(_QUOTED + r" in parents")
_NAME = re.compile(r"\bname\s*=\s*" + _QUOTED)
_MIME_IS = re.compile(r"\bmimeType\s*=\s*" + _QUOTED)
_MIME_NOT = re.compile(r"\bmimeType\s*!=\s*" + _QUOTED)
_PROPERTY = re.compile(r"appProperties has \{ key=" + _QUOTED + r" and value=" + _QUOTED + r" \}")
_NOT_FOUND = {"error": {"code": 404, "status": "NOT_FOUND"}}
_MODIFIED = "2026-12-18T09:30:00.000Z"


def _unescaped(value: str) -> str:
    return re.sub(r"\\(.)", r"\1", value)


@dataclass
class DriveState:
    """The fake server's files (metadata and bytes), every permission made and every ``q`` it was asked."""

    files: dict[str, dict[str, Any]] = field(default_factory=dict)
    data: dict[str, bytes] = field(default_factory=dict)
    permissions: list[dict[str, Any]] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)


def _matches(meta: dict[str, Any], q: str) -> bool:
    checks = (
        all(p in meta["parents"] for p in map(_unescaped, _PARENT.findall(q))),
        all(meta["name"] == n for n in map(_unescaped, _NAME.findall(q))),
        all(meta["mimeType"] == m for m in map(_unescaped, _MIME_IS.findall(q))),
        all(meta["mimeType"] != m for m in map(_unescaped, _MIME_NOT.findall(q))),
        all(meta.get("appProperties", {}).get(_unescaped(k)) == _unescaped(v) for k, v in _PROPERTY.findall(q)),
        "trashed=false" not in q.replace(" ", "") or not meta.get("trashed"),
    )
    return all(checks)


class FakeDrive:
    def __init__(self) -> None:
        self.state = DriveState()

    def add(self, name: str, mime: str, data: bytes = b"", *, parent: str = "root",
            properties: dict[str, str] | None = None) -> str:
        """A file (or folder) the account already holds; returns its Drive id."""
        file_id = f"fake{len(self.state.files) + 1:04d}drivefile"
        meta = {"id": file_id, "name": name, "mimeType": mime, "parents": [parent], "modifiedTime": _MODIFIED,
                **({"size": str(len(data))} if mime != DRIVE_FOLDER_MIME else {}),
                **({"appProperties": dict(properties)} if properties else {})}
        self.state.files[file_id] = meta
        self.state.data[file_id] = data
        return file_id

    def named(self, name: str) -> list[dict[str, Any]]:
        return [m for m in self.state.files.values() if m["name"] == name]

    def _list(self, request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        self.state.queries.append(q)
        size = int(request.url.params.get("pageSize", "100"))
        found = [m for m in self.state.files.values() if _matches(m, q)][:size]
        return httpx.Response(200, json={"files": found})

    def _create(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == DRIVE_UPLOAD_PATH:
            if request.url.params.get("uploadType") != "multipart":
                return httpx.Response(400, json={"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
            message = BytesParser(policy=HTTP).parsebytes(
                b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + request.content)
            head, body = list(message.iter_parts())
            payload = body.get_payload(decode=True)
            meta, data = json.loads(head.get_content()), payload if isinstance(payload, bytes) else b""
        else:
            meta, data = json.loads(request.content), b""
        file_id = self.add(meta["name"], meta.get("mimeType", "application/octet-stream"), data,
                           parent=(meta.get("parents") or ["root"])[0], properties=meta.get("appProperties"))
        return httpx.Response(200, json=self.state.files[file_id])

    def _one(self, request: httpx.Request, file_id: str, verb: str) -> httpx.Response:
        meta = self.state.files.get(file_id)
        if meta is None:
            return httpx.Response(404, json=_NOT_FOUND)
        if verb == "permissions" and request.method == "POST":
            self.state.permissions.append({"file_id": file_id, "body": json.loads(request.content),
                                           "params": dict(request.url.params)})
            return httpx.Response(200, json={"id": f"perm{len(self.state.permissions)}"})
        if verb == "export":
            return httpx.Response(200, content=self.state.data[file_id])
        if verb == "" and request.url.params.get("alt") == "media":
            return httpx.Response(200, content=self.state.data[file_id])
        return httpx.Response(200, json=meta) if verb == "" else httpx.Response(404, json=_NOT_FOUND)

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in (DRIVE_FILES_PATH, DRIVE_UPLOAD_PATH):
            return self._create(request) if request.method == "POST" else self._list(request)
        file_id, _, verb = path.removeprefix(DRIVE_FILES_PATH + "/").partition("/")
        return self._one(request, file_id, verb)


def is_drive_path(path: str) -> bool:
    return path.startswith(DRIVE_FILES_PATH) or path.startswith(DRIVE_UPLOAD_PATH)
