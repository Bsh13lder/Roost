"""One file's bytes out of a bot's workspace, whole or not at all.

The keeper cuts a command's output, so the fixed file script (``roost/programs/file_ops.py``, never a link, never
outside ``/workspace``) hands the file over in base64 pieces. Every piece names the whole file's size and hash: a
file that changes meanwhile, or a piece the keeper altered, is refused, never sent broken."""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Any

from roost.constants import PROGRAM_FILE_OP_TIMEOUT_S, SEND_FILE_MAX_BYTES
from roost.desk import ExecResult
from roost.programs.file_ops import file_ops_command, stderr_facts
from roost.send_file import texts


def _piece(result: ExecResult) -> tuple[bytes, int, str] | None:
    """(the bytes, the whole file's size, its hash), or None when the script refused or its answer is broken."""
    facts = stderr_facts(result.stderr)
    size, digest = facts.get("size"), facts.get("sha256")
    if result.exit_code != 0 or result.timed_out or not isinstance(size, int) or not isinstance(digest, str):
        return None
    try:
        return base64.b64decode(result.stdout, validate=True), size, digest
    except (binascii.Error, ValueError):
        return None


async def read_workspace_file(desk: Any, path: str) -> bytes | str:
    """The file's bytes, or the sentence that says why there are none."""
    data, first = b"", None
    while first is None or len(data) < first[0]:
        got = _piece(await desk.exec(file_ops_command("piece", path, offset=len(data)),
                                     timeout_s=PROGRAM_FILE_OP_TIMEOUT_S))
        if got is None:
            return texts.UNREADABLE_TEXT
        part, size, digest = got
        if size > SEND_FILE_MAX_BYTES:
            return texts.TOO_BIG_TEXT
        if size == 0:
            return texts.EMPTY_TEXT
        first = first or (size, digest)
        if (size, digest) != first or not part:
            return texts.CHANGED_TEXT
        data += part
    return data if hashlib.sha256(data).hexdigest() == first[1] else texts.CHANGED_TEXT
