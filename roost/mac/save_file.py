"""``mac_save_file`` (files to bots, task 5): a file you sent, saved into a shared Mac folder, never over another one.

The bytes come only from the file you sent: the model names it by its number in the run's list (``SentFiles``, taken
once at prepare) and chooses only the folder and the path. ``prepare`` resolves the number to the file's id and the
path to "<folders>/<name>" (the sent name by default); ``execute`` reads the file again by that id for this user and
has the keeper save it with ``free_name``, so a taken name becomes "<stem> (2).<ext>". The line it leaves says
"Saved contract.pdf to Proton Drive / Private / Lawyer" with Undo (to the folder's trash). Roost has no Open action
for a Mac file, so the line offers Undo only. Every refusal is a plain sentence; no word of the file reaches a log.

The saved file gets no clean mark: what it says is outside content, so reading it later taints the run."""

from __future__ import annotations

import html
import posixpath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import MAC_SAVE_EXTS, MAC_SAVE_MAX_BYTES
from roost.desk import DeskUnavailable, KeeperTimeout
from roost.events.hub import EventHub
from roost.files.numbering import BOT, MAIL, OUTSIDE_SOURCES, SENT_SOURCES, file_at
from roost.files.origin import save_title
from roost.files.store import ChatFileStore, FileDamaged
from roost.files.texts import FILE_DAMAGED_TEXT, NO_SUCH_FILE_TEXT
from roost.keeper.macfs.deny import is_denied_name
from roost.keeper.macfs.errors import MacFsError
from roost.mac.activity import activity_body, post_mac_activity, saved_where
from roost.mac.files import MacFiles
from roost.mac.grant_service import GrantService
from roost.mac.models import FileRef, Grant
from roost.mac.texts import MAC_AWAY_TEXT, MAC_SAVE_BOT_TITLE, MAC_SAVE_MAIL_TITLE, mac_error_text
from roost.mac.tools import base_name, pick_folder
from roost.mac.wrap import clean_name
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.talk.store import TalkStore

SAVE_NAME = "mac_save_file"
_FOLDER_MAX = 160
_PATH_MAX = 1024
BAD_SAVE_ARGS_TEXT = "Refused: mac_save_file needs file (its number in the list) and folder."
KEEP_ENDING_TEXT = "Keep the file's own ending: save it as a {ext} file."
DENIED_NAME_TEXT = ("Roost won't save a file or folder named \"{name}\" on your Mac: names like that are kept for "
                    "secrets and hidden files.")
SAVE_SLOW_TEXT = "Your Mac took too long to answer. Look in the folder before you try again: the file may be there."
STEP_GONE_TEXT = "The file or folder isn't there any more."
_SAVE_ERROR_TEXTS = {
    "off_limits": "Roost won't save there: that name or folder is off limits on your Mac.",
    "bad_ext": "Roost can only save PDF, Word, Excel, text, Markdown, CSV or picture files.",
    "exists": "{label} already has too many files with that name. Give it another name.",
    "too_big": f"That file is bigger than {MAC_SAVE_MAX_BYTES // (1024 * 1024)} MB.",
    "bad_data": FILE_DAMAGED_TEXT,
}
# The endings a sent file of each kind may be saved with (the first is used when its name has none).
_KIND_EXTS: dict[str, tuple[str, ...]] = {
    "pdf": (".pdf",), "docx": (".docx",), "xlsx": (".xlsx",), "text": (".txt",), "markdown": (".md", ".markdown"),
    "csv": (".csv",), "image": (".jpg", ".jpeg", ".png", ".webp"),
}


class SaveArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    file: int
    folder: str = Field(min_length=1, max_length=_FOLDER_MAX)
    path: str = Field(default="", max_length=_PATH_MAX)


class SaveStep(BaseModel):
    """The card's stored step: the file by id (read again for this user), never its bytes or the model's words."""
    model_config = ConfigDict(extra="ignore")
    folder: str
    grant_id: str
    path: str
    file_id: str


def _ext(name: str) -> str:
    return posixpath.splitext(name)[1].casefold()


def _escape(text: str) -> str:
    return html.escape(clean_name(text), quote=True)


def sent_name(name: str, kind: str) -> str:
    """The sent file's own name as a file name: its last segment, no control characters, a savable ending."""
    base = clean_name(name.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    allowed = _KIND_EXTS.get(kind, ())
    return base if _ext(base) in allowed or not allowed else f"{base}{allowed[0]}"


def target_path(path: str, name: str, kind: str) -> str:
    """"<folders>/<name>": the path is a folder unless its last part ends like a savable file. Raises ``ValueError``
    with the plain sentence when the ending is another kind's or a part's name is kept for secrets."""
    trimmed = path.strip().strip("/")
    parts = [part.strip() for part in trimmed.split("/")] if trimmed else []
    if parts and _ext(parts[-1]) in MAC_SAVE_EXTS:
        allowed = _KIND_EXTS.get(kind, ())
        if _ext(parts[-1]) not in allowed:
            raise ValueError(KEEP_ENDING_TEXT.format(ext=allowed[0] if allowed else _escape(_ext(name))))
    else:
        parts = [*parts, name]
    for part in parts:
        if part.startswith(".") or is_denied_name(part):
            raise ValueError(DENIED_NAME_TEXT.format(name=_escape(part)))
    return "/".join(parts)


def _save_error(code: str, label: str) -> str:
    text = _SAVE_ERROR_TEXTS.get(code)
    return text.format(label=label) if text is not None else mac_error_text(code, label)


class MacSave:
    names: frozenset[str] = frozenset({SAVE_NAME})

    def __init__(self, grants: GrantService, files: MacFiles, store: ChatFileStore, talk: TalkStore,
                 events: EventHub) -> None:
        self._grants, self._files, self._store = grants, files, store
        self._talk, self._events = talk, events

    async def prepare(self, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | str:
        try:
            args = SaveArgs.model_validate(arguments)
        except ValidationError:
            return BAD_SAVE_ARGS_TEXT
        listed = await ctx.files.listed() if ctx.files is not None else ()
        meta = file_at(listed, args.file)
        if meta is None:
            return NO_SUCH_FILE_TEXT
        grant = pick_folder(await self._grants.for_bot(ctx.user_id, ctx.bot_id) or (), args.folder)
        if isinstance(grant, str):
            return grant
        if grant.access != "read_write":
            return mac_error_text("read_only", clean_name(grant.label))
        if meta.kind not in _KIND_EXTS:      # a file no Mac save knows (kind "other") is never saved, whatever its name
            return _SAVE_ERROR_TEXTS["bad_ext"]
        name = sent_name(meta.name, meta.kind)
        try:
            path = target_path(args.path, name, meta.kind)
        except ValueError as exc:
            return str(exc)
        where = saved_where(grant.label, path)
        # A mail's file: its name is a stranger's, and the title is replayed in the card's answer line.
        title = (MAC_SAVE_MAIL_TITLE.format(where=where) if meta.source == MAIL
                 else save_title(meta, where) if meta.origin
                 else MAC_SAVE_BOT_TITLE.format(where=where) if meta.source == BOT
                 else f"Save “{base_name(path)}” to {where}")
        return PendingCall(
            tool=SAVE_NAME, topic="files", title=title, detail=clean_name(path),
            arguments={"folder": grant.label, "grant_id": grant.id, "path": path, "file_id": meta.id})

    async def execute(self, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            step = SaveStep.model_validate(resolved)
        except ValidationError:
            return ToolOutcome(STEP_GONE_TEXT, failed=True)
        grants = await self._grants.for_bot(ctx.user_id, ctx.bot_id) or ()
        grant = next((g for g in grants if g.id == step.grant_id), None)
        if grant is None:
            return ToolOutcome(mac_error_text("no_grant", clean_name(step.folder)), failed=True)
        if grant.access != "read_write":
            return ToolOutcome(mac_error_text("read_only", clean_name(grant.label)), failed=True)
        try:
            stored = await self._store.get(ctx.user_id, step.file_id)
        except FileDamaged:
            return ToolOutcome(FILE_DAMAGED_TEXT, failed=True)
        same_chat = stored is not None and (ctx.thread_id is None or stored.thread_id == ctx.thread_id)
        if stored is None or not same_chat or stored.meta.source not in SENT_SOURCES:
            return ToolOutcome(NO_SUCH_FILE_TEXT, failed=True)
        if stored.meta.kind not in _KIND_EXTS:
            return ToolOutcome(_SAVE_ERROR_TEXTS["bad_ext"], failed=True)
        return await self._save(grant, step.path, stored.data, ctx, outside=stored.meta.source in OUTSIDE_SOURCES)

    async def run(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        pending = await self.prepare(arguments, ctx)
        if isinstance(pending, str):
            return ToolOutcome(pending)
        return await self.execute(dict(pending.arguments), ctx)

    async def _save(self, grant: Grant, path: str, data: bytes, ctx: RecordContext, *,
                    outside: bool = False) -> ToolOutcome:
        """``outside``: a mail attachment or a fetched file, whose name came from outside, so reading it back taints the run."""
        label = clean_name(grant.label)
        try:
            saved = await self._files.save(FileRef(grant.id, ctx.bot_id, path), data, parents=True, free_name=True)
        except MacFsError as exc:
            return ToolOutcome(_save_error(exc.code, label), failed=True)
        except KeeperTimeout:
            return ToolOutcome(SAVE_SLOW_TEXT, failed=True)
        except DeskUnavailable:
            return ToolOutcome(MAC_AWAY_TEXT, failed=True)
        if ctx.thread_id is not None:
            undo = {"grant_id": grant.id, "kind": "saved", "path": saved.path, "expected_sha256": saved.sha256}
            body = activity_body("save", grant.label, saved.path, undo=undo)
            await post_mac_activity(self._talk, self._events, ctx.user_id, ctx.thread_id, ctx.bot_id, body)
        name = _escape(base_name(saved.path))   # a sent file's name, read back by the model: escaped, in quotes
        return ToolOutcome(f"Saved \"{name}\" to {saved_where(grant.label, saved.path)}.", created=True,
                           tainted=outside)
