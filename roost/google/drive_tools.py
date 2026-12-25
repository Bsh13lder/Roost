"""``DriveTools``: ``drive_list`` and ``drive_read`` (reads), ``drive_save`` and ``drive_share`` (``drive_writes.py``)
on the Roost folder of each Google account this bot may use whose Drive is connected (Google mail and Drive, task 6).

A file id is ``<account short>:<drive id>`` and names one of this bot's accounts only. Names are shown escaped and in
quotes, and count as outside text (a file saved from a mail carries a stranger's name): a listing that shows any
row, a read and a share's result taint the run, like mail_search. A file's text reaches the model as one escaped
``<untrusted_file>`` and taints the run."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import CU_READ_FIND_MAX, DRIVE_EXPORTS, DRIVE_FILE_MAX_BYTES, DRIVE_LIST_MAX
from roost.files.kinds import sniff_kind
from roost.files.prompt import size_text
from roost.files.store import ChatFileStore
from roost.files.text import FileUnreadable, file_text
from roost.files.texts import UNREADABLE_TEXT
from roost.files.tools import quoted_name, wrap_file_text
from roost.google import texts
from roost.google.accounts_pick import drive_id, find_drive, pick, shown_name, with_drive
from roost.google.drive import Drive, DriveFile, NoSuchDriveFile, RoostFolders, folder_parts, where_text
from roost.google.drive_writes import DRIVE_SAVE, DRIVE_SHARE, DriveWrites
from roost.google.models import GoogleAccount, GoogleRefused, NeedsSignIn, NoSuchGoogleAccount
from roost.google.store import GoogleStore
from roost.google.tokens import AccessTokens
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.timezones import local_tz

DRIVE_LIST = "drive_list"
DRIVE_READ = "drive_read"
_ACTIVITY = {DRIVE_LIST: "looking in your Google Drive", DRIVE_READ: "reading a Google Drive file",
             DRIVE_SAVE: "saving a file to your Google Drive", DRIVE_SHARE: "sharing a Google Drive file"}
_KINDS = {"application/vnd.google-apps.folder": "folder", "application/vnd.google-apps.document": "Google Doc",
          "application/vnd.google-apps.spreadsheet": "Google Sheet", "application/pdf": "PDF",
          "text/plain": "text", "text/markdown": "Markdown", "text/csv": "CSV",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word",
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "Excel"}


class ListArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    folder: str | None = Field(default=None, max_length=400)
    account: str | None = Field(default=None, max_length=200)


class ReadArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    id: str = Field(min_length=1, max_length=300)
    page: int = Field(default=1, ge=1)
    find: str | None = Field(default=None, min_length=1, max_length=CU_READ_FIND_MAX)


class Refusal(GoogleRefused):
    """A plain sentence that ends the call (nothing ran)."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(account: GoogleAccount, f: DriveFile) -> str:
    kind = _KINDS.get(f.mime.split(";")[0], "file")
    size = "—" if f.is_folder or f.mime in DRIVE_EXPORTS else size_text(f.size)
    when = f.modified.astimezone(local_tz()).strftime("%d %b %Y %H:%M") if f.modified else "—"
    return f"{drive_id(account, f.id)} · {quoted_name(f.name)} · {kind} · {size} · {when}"


class DriveAccess:
    """The bot's accounts with Drive, an account's token, and the Roost folders: shared by the reads and writes."""

    def __init__(self, store: GoogleStore, tokens: AccessTokens, drive: Drive, now: Callable[[], str]) -> None:
        self.store, self.tokens, self.drive, self._now = store, tokens, drive, now
        self.folders = RoostFolders(drive)

    async def accounts(self, ctx: RecordContext, name: str | None) -> tuple[GoogleAccount, ...]:
        picked = pick(await self.store.for_bot(ctx.user_id, ctx.bot_id), name)
        found = with_drive(picked) if not isinstance(picked, str) else picked
        if isinstance(found, str):
            raise Refusal(found)
        return found

    async def token(self, ctx: RecordContext, account: GoogleAccount) -> str:
        try:
            return await self.tokens.token_for(ctx.user_id, account.id)
        except NeedsSignIn as exc:
            if ctx.from_routine and account.expired_told_at is not None:
                raise Refusal(texts.STILL_SIGNED_OUT.format(name=shown_name(account))) from None
            if ctx.from_routine:
                await self.store.mark(ctx.user_id, account.id, expired_told_at=self._now())
            raise Refusal(str(exc)) from None
        except NoSuchGoogleAccount:
            raise Refusal(texts.NO_SUCH_FILE) from None


class DriveTools:
    names: frozenset[str] = frozenset({DRIVE_LIST, DRIVE_READ, DRIVE_SAVE, DRIVE_SHARE})

    def __init__(self, store: GoogleStore, tokens: AccessTokens, drive: Drive, files: ChatFileStore, *,
                 now: Callable[[], str] = _utc_now) -> None:
        self._access = DriveAccess(store, tokens, drive, now)
        self._writes = DriveWrites(self._access, files)

    def activity(self, name: str) -> str:
        return _ACTIVITY.get(name, "using your Google Drive")

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            if name == DRIVE_LIST:
                return await self._list(arguments, ctx)
            if name == DRIVE_READ:
                return await self._read(arguments, ctx)
            return await self._writes.run(name, arguments, ctx)
        except NoSuchDriveFile:
            return ToolOutcome(texts.NO_SUCH_FILE, failed=name in (DRIVE_SAVE, DRIVE_SHARE))
        except GoogleRefused as exc:
            return ToolOutcome(str(exc), failed=name in (DRIVE_SAVE, DRIVE_SHARE))

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | str | None:
        """The Save or Share card's step, or the sentence that refuses it before any card."""
        try:
            return await self._writes.prepare(name, arguments, ctx)
        except NoSuchDriveFile:
            return texts.NO_SUCH_FILE
        except GoogleRefused as exc:
            return str(exc)

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A stored step after the owner's OK (a card's Yes, an accepted plan, Do it on a skip)."""
        if name not in (DRIVE_SAVE, DRIVE_SHARE):
            return await self.run(name, resolved, ctx)
        try:
            return await self._writes.execute(name, resolved, ctx)
        except NoSuchDriveFile:
            return ToolOutcome(texts.NO_SUCH_FILE, failed=True)
        except GoogleRefused as exc:
            return ToolOutcome(str(exc), failed=True)

    async def _list(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = ListArgs.model_validate(arguments)
        except ValidationError:
            return ToolOutcome(texts.BAD_DRIVE_LIST)
        parts = folder_parts(args.folder)
        sections = [await self._list_one(ctx, account, parts) for account in await self._access.accounts(
            ctx, args.account)]
        # A row's name may be a stranger's words (a mail's file saved here): any row taints, like mail_search.
        return ToolOutcome("\n\n".join(text for text, _ in sections), tainted=any(rows for _, rows in sections))

    async def _list_one(self, ctx: RecordContext, account: GoogleAccount,
                        parts: tuple[str, ...]) -> tuple[str, bool]:
        """One account's section, and whether it shows any file's row."""
        try:
            token = await self._access.token(ctx, account)
            folder = await self._access.folders.folder(token, account.id, parts, make=False)
            if folder is None:
                return texts.NO_SUCH_FOLDER.format(folder=quoted_name(" / ".join(parts))[1:-1]), False
            found = await self._access.drive.children(token, folder)
        except NoSuchDriveFile:          # the kept Roost folder was removed: found or made again next time
            self._access.folders.forget(account.id)
            return texts.DRIVE_UNREACHABLE, False
        except GoogleRefused as exc:     # one account's sign-in or answer never hides the others' files
            return str(exc), False
        where = quoted_name(where_text(parts))[1:-1]
        if not found:
            return texts.DRIVE_EMPTY.format(where=where, account=shown_name(account)), False
        lines = [texts.DRIVE_LIST_LEAD.format(where=where, account=shown_name(account)),
                 *(_row(account, f) for f in found[:DRIVE_LIST_MAX])]
        if len(found) > DRIVE_LIST_MAX:
            lines.append(texts.DRIVE_LIST_CUT.format(max=DRIVE_LIST_MAX))
        return "\n".join(lines), True

    async def _read(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = ReadArgs.model_validate(arguments)
        except ValidationError:
            return ToolOutcome(texts.BAD_DRIVE_READ)
        ref = find_drive(await self._access.accounts(ctx, None), args.id)
        if ref is None:
            return ToolOutcome(texts.NO_SUCH_FILE)
        token = await self._access.token(ctx, ref.account)
        meta = await self._access.drive.meta(token, ref.file_id)
        if meta.is_folder:
            return ToolOutcome(texts.DRIVE_FOLDER_IS)
        if meta.size > DRIVE_FILE_MAX_BYTES:
            return ToolOutcome(texts.DRIVE_TOO_BIG.format(mb=DRIVE_FILE_MAX_BYTES // (1024 * 1024)))
        exported = DRIVE_EXPORTS.get(meta.mime)
        if exported is not None:
            data, kind = await self._access.drive.export(token, ref.file_id, exported[0]), exported[1]
        else:
            data = await self._access.drive.media(token, ref.file_id)
            kind = sniff_kind(meta.name, data)
        if kind is None or kind == "image":
            return ToolOutcome(texts.CANT_READ_KIND)
        try:
            found = await file_text(data, kind, page=args.page, find=args.find)   # type: ignore[arg-type]
        except FileUnreadable as exc:
            said = UNREADABLE_TEXT.get(exc.reason, UNREADABLE_TEXT["broken"])
            return ToolOutcome(said.format(name=quoted_name(meta.name)), tainted=True)   # the name is outside text
        return ToolOutcome(wrap_file_text(meta.name, found), tainted=True)
