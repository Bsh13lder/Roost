"""``drive_save`` and ``drive_share`` (Google mail and Drive, task 6).

``drive_save`` is ``mac_save_file``'s twin for Google Drive: the bytes come only from a file you sent (or a bot kept
from a mail) in this chat, named by its number; the model chooses only the folder inside Roost and the account. Its
step stores the file by id and the account by id, and ``execute`` reads the file again for this user and this chat.
It never writes over a file: a taken name becomes "<stem> (2).<ext>" … "(50)". A file that came with a mail keeps
its outside mark: saving it taints the run, and its card says its name came from outside.

``drive_share`` always asks: its card shows File, With (the address, plainly) and Can, and only that card's Yes (or
the owner's Do it on a kept skip) shares, with Google's own notification email. A model's call never shares."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import APPROVAL_TITLE_MAX_CHARS, DRIVE_FILE_MAX_BYTES, DRIVE_FREE_NAME_MAX
from roost.files.kinds import mime_for
from roost.files.numbering import BOT, OUTSIDE_SOURCES, SENT_SOURCES, file_at
from roost.files.origin import save_title
from roost.files.store import ChatFileStore, FileDamaged
from roost.files.texts import FILE_DAMAGED_TEXT, NO_SUCH_FILE_TEXT
from roost.files.tools import quoted_name
from roost.google import texts
from roost.google.accounts_pick import find_drive, shown_name
from roost.google.drive import NoSuchDriveFile, folder_parts, free_names, where_text
from roost.google.mail_files import file_name
from roost.google.mail_send import checked_address
from roost.google.models import GoogleAccount, GoogleRefused
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome

if TYPE_CHECKING:
    from roost.google.drive_tools import DriveAccess

DRIVE_SAVE = "drive_save"
DRIVE_SHARE = "drive_share"
_CAN = {"reader": "View", "commenter": "View and comment"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)


class SaveArgs(_Strict):
    file: int
    folder: str | None = Field(default=None, max_length=400)
    account: str | None = Field(default=None, max_length=200)


class StoredSave(_Strict):
    """The Save card's stored step: the file and account by id (read again for this user), the folder's words."""
    file: str = Field(max_length=500)
    account: str = Field(max_length=200)
    folder: str = Field(max_length=1_000)
    parts: list[str] = Field(max_length=10)
    account_id: str = Field(min_length=1, max_length=100)
    file_id: str = Field(min_length=1, max_length=100)


class ShareArgs(_Strict):
    id: str = Field(min_length=1, max_length=300)
    email: str = Field(min_length=3, max_length=300)
    role: Literal["reader", "commenter"]


class StoredShare(_Strict):
    file: str = Field(max_length=500)
    with_: str = Field(alias="with", min_length=3, max_length=300)
    can: str = Field(max_length=50)
    account_id: str = Field(min_length=1, max_length=100)
    drive_id: str = Field(min_length=1, max_length=300)
    role: Literal["reader", "commenter"]


def _one_account(accounts: tuple[GoogleAccount, ...], named: bool) -> GoogleAccount:
    if len(accounts) == 1 or named:
        return accounts[0]
    raise GoogleRefused(texts.PICK_DRIVE_ACCOUNT.format(names=", ".join(shown_name(a) for a in accounts)))


class DriveWrites:
    def __init__(self, access: "DriveAccess", files: ChatFileStore) -> None:
        self._access, self._files = access, files

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A save runs as its own step; a model's ``drive_share`` never shares here (only its card's step does)."""
        if name == DRIVE_SHARE:
            return ToolOutcome(texts.DRIVE_SHARE_ASKS, failed=True)
        step = await self.prepare(name, arguments, ctx)
        return await self.execute(name, dict(step.arguments), ctx)

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall:
        return await (self._prepare_share if name == DRIVE_SHARE else self._prepare_save)(arguments, ctx)

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        return await (self._share if name == DRIVE_SHARE else self._save)(resolved, ctx)

    async def _prepare_save(self, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall:
        try:
            args = SaveArgs.model_validate(arguments)
        except ValidationError:
            raise GoogleRefused(texts.BAD_DRIVE_SAVE) from None
        parts = folder_parts(args.folder)
        listed = await ctx.files.listed() if ctx.files is not None else ()
        meta = file_at(listed, args.file)
        if meta is None:
            raise GoogleRefused(NO_SUCH_FILE_TEXT)
        account = _one_account(await self._access.accounts(ctx, args.account), args.account is not None)
        shown = file_name(meta.name)
        where = where_text(parts)
        stored = {"file": shown, "account": account.name, "folder": where, "parts": list(parts),
                  "account_id": account.id, "file_id": meta.id}
        from_mail = meta.source in OUTSIDE_SOURCES   # a mail's or fetched file: its name came from outside, so only its row shows it
        fixed = texts.DRIVE_SAVE_BOT_TITLE if meta.source == BOT else texts.DRIVE_SAVE_MAIL_TITLE
        title = (save_title(meta, where) or fixed.format(where=where) if from_mail
                 else texts.DRIVE_SAVE_TITLE.format(name=shown, where=where))[:APPROVAL_TITLE_MAX_CHARS]
        return PendingCall(tool=DRIVE_SAVE, arguments=stored, topic="files", title=title, tainted_basis=from_mail)

    async def _account(self, ctx: RecordContext, account_id: str) -> GoogleAccount | None:
        return next((a for a in await self._access.accounts(ctx, None) if a.id == account_id), None)

    async def _save(self, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            step = StoredSave.model_validate(resolved)
            parts = folder_parts(" / ".join(step.parts))
        except (ValidationError, GoogleRefused):
            return ToolOutcome(NO_SUCH_FILE_TEXT, failed=True)
        account = await self._account(ctx, step.account_id)
        if account is None:
            return ToolOutcome(texts.NO_DRIVE.format(account=quoted_name(step.account)[1:-1]), failed=True)
        try:
            stored = await self._files.get(ctx.user_id, step.file_id)
        except FileDamaged:
            return ToolOutcome(FILE_DAMAGED_TEXT, failed=True)
        same_chat = stored is not None and (ctx.thread_id is None or stored.thread_id == ctx.thread_id)
        if stored is None or not same_chat or stored.meta.source not in SENT_SOURCES:
            return ToolOutcome(NO_SUCH_FILE_TEXT, failed=True)
        if len(stored.data) > DRIVE_FILE_MAX_BYTES:
            return ToolOutcome(texts.DRIVE_TOO_BIG.format(mb=DRIVE_FILE_MAX_BYTES // (1024 * 1024)), failed=True)
        token = await self._access.token(ctx, account)
        try:
            folder = await self._access.folders.folder(token, account.id, parts, make=True)
            if folder is None:
                raise GoogleRefused(texts.DRIVE_NOT_TAKEN)
            name = await self._free_name(token, folder, file_name(stored.meta.name))
            await self._access.drive.upload(token, folder, name, mime_for(stored.meta.kind, stored.data),
                                            stored.data)
        except NoSuchDriveFile:      # the kept Roost folder was removed: found or made again next time
            self._access.folders.forget(account.id)
            raise GoogleRefused(texts.DRIVE_UNREACHABLE) from None
        said = texts.DRIVE_SAVED.format(name=quoted_name(name)[1:-1], where=quoted_name(where_text(parts))[1:-1])
        return ToolOutcome(said, created=True, tainted=stored.meta.source in OUTSIDE_SOURCES)

    async def _free_name(self, token: str, folder: str, name: str) -> str:
        for candidate in free_names(name):
            if await self._access.drive.child(token, folder, candidate, folder=False) is None:
                return candidate
        raise GoogleRefused(texts.DRIVE_NAME_TAKEN.format(max=DRIVE_FREE_NAME_MAX))

    async def _prepare_share(self, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall:
        try:
            args = ShareArgs.model_validate(arguments)
        except ValidationError:
            raise GoogleRefused(texts.BAD_DRIVE_SHARE) from None
        email = checked_address(args.email)
        ref = find_drive(await self._access.accounts(ctx, None), args.id)
        if ref is None:
            raise GoogleRefused(texts.NO_SUCH_FILE)
        meta = await self._access.drive.meta(await self._access.token(ctx, ref.account), ref.file_id)
        stored = {"file": file_name(meta.name), "with": email, "can": _CAN[args.role],
                  "account_id": ref.account.id, "drive_id": ref.file_id, "role": args.role}
        title = f"{texts.DRIVE_SHARE_TITLE} · {ref.account.name}"[:APPROVAL_TITLE_MAX_CHARS]
        return PendingCall(tool=DRIVE_SHARE, arguments=stored, topic="files", title=title,
                           tainted_basis=True)   # a file's name may have come from outside (a mail's file)

    async def _share(self, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            step = StoredShare.model_validate(resolved)
        except ValidationError:
            return ToolOutcome(texts.DRIVE_SHARE_GONE, failed=True)
        account = await self._account(ctx, step.account_id)
        if account is None:
            return ToolOutcome(texts.DRIVE_SHARE_GONE, failed=True)
        email = checked_address(step.with_)
        await self._access.drive.share(await self._access.token(ctx, account), step.drive_id, email, step.role)
        said = texts.DRIVE_SHARED.format(name=quoted_name(step.file)[1:-1], email=email,
                                         can=texts.DRIVE_CAN[step.role])
        return ToolOutcome(said, tainted=True)   # the file's name may be a stranger's words (a mail's file)
