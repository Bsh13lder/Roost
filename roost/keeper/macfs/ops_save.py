"""Saving a file you sent (``mac_save_file``): its own bytes, written as a new file, never over another one.

The same rules as every write: a ``read_write`` grant, an ``openat`` walk with no link (``parents`` makes missing
folders, never a dot or denied one), the deny list on every part, and the no-clobber create (the bytes written once to a temp
file, then ``link``, which fails when the name is taken). With ``free_name`` a taken name becomes "<stem> (2).<ext>",
"(3)" ... up to ``MAC_SAVE_FREE_NAME_MAX``: each try is its own atomic ``link`` of the same temp file, so two saves
racing for one name both land and neither replaces anything. A folder that refuses links (a File Provider drive)
gets an ``O_EXCL`` create on each name instead, still never over another file."""

from __future__ import annotations

import base64
import binascii
import os

from roost.constants import MAC_SAVE_EXTS, MAC_SAVE_FREE_NAME_MAX, MAC_SAVE_MAX_BYTES
from roost.keeper.macfs.atomic import create_first_free, sha256_hex
from roost.keeper.macfs.deny import is_denied_name
from roost.keeper.macfs.errors import MacFsError
from roost.keeper.macfs.grants import KeeperGrant
from roost.keeper.macfs.paths import open_dir, open_dir_making, split_rel


def save_parts(path: str) -> tuple[str, ...]:
    """The path's parts, its last one a file name with a savable ending (``bad_path``, ``off_limits``, ``bad_ext``)."""
    parts = split_rel(path)
    if not parts:
        raise MacFsError("bad_path")
    if os.path.splitext(parts[-1])[1].casefold() not in MAC_SAVE_EXTS:
        raise MacFsError("bad_ext")
    return parts


def decode_data(encoded: str) -> bytes:
    """The sent bytes: strict base64, at most ``MAC_SAVE_MAX_BYTES``."""
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise MacFsError("bad_data") from None
    if len(data) > MAC_SAVE_MAX_BYTES:
        raise MacFsError("too_big")
    return data


def free_names(name: str, *, free: bool) -> list[str]:
    """The names to try in order: the name itself, then (with ``free``) "<stem> (2).<ext>" ... none of them denied."""
    stem, ext = os.path.splitext(name)
    tries = [name] + ([f"{stem} ({n}){ext}" for n in range(2, MAC_SAVE_FREE_NAME_MAX + 1)] if free else [])
    return [candidate for candidate in tries if not is_denied_name(candidate)]


def save_file(mac, grant: KeeperGrant, root_fd: int, body) -> dict[str, object]:
    if grant.access != "read_write":
        raise MacFsError("read_only")
    parts = save_parts(body.path)
    data = decode_data(body.data_b64)
    walk = open_dir_making if getattr(body, "parents", False) else open_dir
    dir_fd = walk(root_fd, parts[:-1], mac.home)
    try:
        chosen = create_first_free(dir_fd, free_names(parts[-1], free=bool(getattr(body, "free_name", False))), data)
    finally:
        os.close(dir_fd)
    return {"path": "/".join((*parts[:-1], chosen)), "sha256": sha256_hex(data), "size": len(data)}
