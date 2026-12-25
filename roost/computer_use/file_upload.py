"""``upload_file`` (get it and send it to me, 2026-12-19): any file of this chat's file list into a page's file box.

The list is the run's own (``SentFiles.listed()``, the one ``read_file_sent``, ``mac_save_file``, ``drive_save`` and
fetch_file's "It's file n" use: the list the prompt showed, then files fetched or kept mid-run at its end). Everything
else is ``upload_picture``'s way (``picture_upload.py``): a page inside the run's site fence, the file box by a look's
number or the one a click just tried to open, a handoff or room told it needs your OK, and the owner-chat reviewer in
your own chat (``fits`` puts it in at once, "(auto-checked)"). An OK (that ``fits`` or your Yes) covers only that
same file on that same site for the rest of the run (final review, 2026-12-19): another file or site asks again, a
photo OK never covers a file and a file OK never a photo. Anywhere else it is the Ask card ("Attach a file to
<site>?": Site, File box, File). The File row says where the file came from in fixed words ("a file you sent",
"kept from an email", "fetched from a link", or
``roost/files/origin.py``'s words); a file whose name came from outside shows only its kind, size and
source: its name is never in a title, a row or a reply. Yes checks the page is on
the same site and the file is still in that chat, then Roost (never the model) puts its bytes into that one box as
the file's own name and type; a box whose ``accept`` list leaves it out says "That file box only takes <list>." A
``ComputerUse`` mixin; a free screen act (``CU_FREE_ACT_TOOLS``)."""

from __future__ import annotations

import logging
from typing import Final

from roost.approvals.models import ArgRow, PendingCall, StepOutcome
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.approvals.upload_hosts import FILE_UPLOAD_TOOL
from roost.computer_use import session as loop
from roost.computer_use.models import ActResolution, PageTarget, UploadFileIn, resolution_to_json
from roost.computer_use.outcome import CuOutcome
from roost.computer_use.picture_upload import (
    BOX_OFF_TEXT, BOX_ROW, NO_FILE_BOX_TEXT, OFF_FENCE_TEXT, OWNER_BOX_OFF_TEXT, SITE_ROW, _box_words,
    _not_put, _one_ok_covers,
)
from roost.constants import CU_UPLOAD_FILE_ROW_MAX_CHARS
from roost.desk.file_box import BOX_OFF, NOT_IMAGES, PUT, refused_kind
from roost.desk.stuck import host_of_url
from roost.files.names import clean_name
from roost.files.numbering import BOT, MAIL, OUTSIDE_SOURCES, SENT_SOURCES, YOU, file_at, numbered_files
from roost.files.origin import origin_words, shows_name
from roost.files.prompt import kind_label, size_text
from roost.files.store import ChatFileStore, FileDamaged, FileMeta, StoredFile
from roost.talk.gate import GateContext
from roost.vault.models import normalise_host

logger = logging.getLogger(__name__)

FILE_AUDIT_ACTION: Final = "file_uploaded"
FILE_ROW: Final = "file_row"
FILE_ROW_LABELS: Final = {SITE_ROW: "Site", BOX_ROW: "File box", FILE_ROW: "File"}
FILE_CARD_TITLE: Final = "Attach a file to {host}?"
FILE_CARD_DETAIL: Final = "Allow covers this file, on {host}, for this task."
# Where the file came from, in fixed words (the reviewer and the card tell them apart; never an outside name).
FILE_SOURCE_WORDS: Final = {YOU: "a file you sent", MAIL: "kept from an email", BOT: "fetched from a link"}
NO_FILES_TEXT: Final = ("There are no files in this chat to attach. Ask the user to attach the file to a message "
                        "here.")
WHICH_FILE_TEXT: Final = ("There are {count} files in this chat's file list: give file as a number from 1 to "
                          "{count}.")
NO_FILE_BOX_FILE_TEXT: Final = ("Give the file box's number from your newest look, or first click the page's upload "
                                "button and then call upload_file without a number.")
FILE_BOX_CHANGED_TEXT: Final = ("The page or its file box changed since you asked, so nothing was attached. Look, "
                                "then call upload_file again.")
FILE_GONE_TEXT: Final = "That file is gone from the chat, so nothing was attached."
NOT_KIND_TEXT: Final = "That file box only takes {accept}."
ATTACHED_TEXT: Final = ("Put the file into the file box on {host}. Look to check the page took it, then carry on "
                        "(the page may still need you to click Save, Upload or Send).")
ATTACHED_LINE: Final = "Attached a file to {host}"
# Your own lines under the card when a Yes didn't attach it (never the bot's tool words).
OWNER_FILE_BOX_CHANGED_TEXT: Final = "Nothing was attached: the page on {host} changed before the file went in."
OWNER_FILE_GONE_TEXT: Final = "Nothing was attached: that file is no longer in this chat."
OWNER_NOT_KIND_TEXT: Final = "Nothing was attached: that file box on {host} only takes {accept}."
_ANY_OTHER_KIND: Final = "other kinds of files"


def file_row(meta: FileMeta) -> str:
    """The card's File row: "<Kind>, <size>, <source>", after the name only when the file is yours or the bot's own
    (an outside name never)."""
    label = kind_label(meta.kind)
    origin = origin_words(meta) or FILE_SOURCE_WORDS.get(meta.source, "")
    words = f"{label[:1].upper()}{label[1:]}, {size_text(meta.size)}, {origin}"
    words = words.rstrip(", ")
    if meta.source in OUTSIDE_SOURCES and not shows_name(meta):
        return words
    return f"{meta.name} ({words})"[:CU_UPLOAD_FILE_ROW_MAX_CHARS]


class FileUpload:
    """Mixed into ``ComputerUse`` beside ``PictureUpload``: every attribute it reads is the runner's."""

    async def _chat_files(self) -> tuple[FileMeta, ...]:
        """The run's own numbered list (``SentFiles.listed()``), so ``file=n`` is the number the bot was shown; a
        loop with no run list (a test rig) numbers the chat's files afresh."""
        if not self._run.thread_id:
            return ()
        if self._run.files is not None:
            return await self._run.files.listed()
        return await numbered_files(ChatFileStore(self._run.config), self._run.user_id, self._run.thread_id)

    async def _upload_file(self, args: UploadFileIn, ctx: GateContext) -> CuOutcome:
        """The first call: the box and the file are found here, the card shows both."""
        await self._ready()
        self._require_hands()
        url = await self._desk.page().url()
        host = normalise_host(host_of_url(url))
        if self._fence is None or not host or not self._fence.allows(host):
            return CuOutcome(OFF_FENCE_TEXT.format(host=host or "this site"))
        files = await self._chat_files()
        chosen = file_at(files, args.file)
        if chosen is None:
            return CuOutcome(WHICH_FILE_TEXT.format(count=len(files)) if files else NO_FILES_TEXT)
        node_id, target, why = await self._file_box(args)
        if why:
            return CuOutcome(NO_FILE_BOX_FILE_TEXT if why == NO_FILE_BOX_TEXT else why)
        if ctx.approval is None or not ctx.approval.cards:     # a handoff or room run parks no card
            return CuOutcome(NEEDS_YOUR_OK_TEXT)
        covers = _one_ok_covers(ctx, FILE_UPLOAD_TOOL)
        card = _file_card(args, chosen, node_id, target, url, host, covers=covers)
        if covers and (host, chosen.id) in self._file_oks | ctx.approval.upload_files:
            return await self._upload_now(card)                # an OK covers this same file on this same site
        return await self._reviewed_or_card(card, host, ctx)

    async def _kept_file(self, file_id: str) -> StoredFile | None:
        """The card's file, only while it is still in this run's chat; ``None`` when gone or damaged."""
        try:
            kept = await ChatFileStore(self._run.config).get(self._run.user_id, file_id)
        except FileDamaged:
            return None
        if kept is None or kept.thread_id != self._run.thread_id or kept.meta.source not in SENT_SOURCES:
            return None
        return kept

    async def file_rerun(self, step: PendingCall, stored: ActResolution, *, mark: str = "") -> StepOutcome:
        """Your Yes (or an OK that covers it): the same site on the page, the same file still in this chat, then
        that file into that box. ``mark``: "(auto-checked)" after the owner-chat reviewer's ``fits``."""
        arguments = step.arguments
        host = normalise_host(host_of_url(await self._desk.page().url()))
        site = str(arguments.get(SITE_ROW, "")) or host or "the site"
        if not host or host != str(arguments.get(SITE_ROW, "")) or host != normalise_host(stored.host):
            return _not_put(FILE_BOX_CHANGED_TEXT, OWNER_FILE_BOX_CHANGED_TEXT.format(host=site))
        kept = await self._kept_file(str(arguments.get("file_id")))
        if kept is None:
            return StepOutcome(False, FILE_GONE_TEXT, owner_text=OWNER_FILE_GONE_TEXT)
        mime = kept.mime.split(";")[0].strip()
        try:
            word = await self._desk.page().put_file(int(arguments.get("node_id") or 0), clean_name(kept.meta.name),
                                                    mime, kept.data)
        finally:
            self.state = loop.after_open(self.state)      # the page may have changed: the next act looks first
        if word != PUT:
            logger.warning("upload_file for bot %s on %s: not put: %s", self._run.bot_id, host,
                           "not_kind" if refused_kind(word) is not None else word)
            return _file_not_put(word, host)
        await self._gate.record_approved(self._run.user_id, self._run.bot_id, FILE_AUDIT_ACTION,
                                         {"site": host, "file_id": kept.meta.id}, reason="approved", tainted=True)
        line = ATTACHED_LINE.format(host=host)
        await self._announce(f"{line} {mark}" if mark else line)
        logger.info("upload_file for bot %s on %s: put", self._run.bot_id, host)
        return StepOutcome(True, ATTACHED_TEXT.format(host=host), tainted=True)


def _file_card(args: UploadFileIn, chosen: FileMeta, node_id: int, target: PageTarget | None, url: str, host: str,
               *, covers: bool) -> PendingCall:
    """Every stored argument is shown or is a fixed hidden key; no picture, and no outside name anywhere."""
    arguments = {"index": args.index, "file": args.file, "file_id": chosen.id, "node_id": node_id,
                 SITE_ROW: host, BOX_ROW: _box_words(target), FILE_ROW: file_row(chosen)}
    rows = tuple(ArgRow(key, label, str(arguments[key])) for key, label in FILE_ROW_LABELS.items())
    # No target in the frozen act, as upload_picture's: the box's words never make this a Send or Pay card.
    page = ActResolution(tool="click", url=url, host=host, target=None, point=None, covered_by="", nav_host="",
                         commit="send")
    return PendingCall(tool=FILE_UPLOAD_TOOL, arguments=arguments, topic="browsing",
                       title=FILE_CARD_TITLE.format(host=host), detail=FILE_CARD_DETAIL.format(host=host) if covers
                       else "", floor="commit_click", rows=rows, act=resolution_to_json(page))


def _file_not_put(word: str, host: str) -> StepOutcome:
    """Nothing went in: the bot's sentence, and yours under the card."""
    accept = "" if word == NOT_IMAGES else refused_kind(word)     # NOT_IMAGES: a JPEG file the box left out
    if accept is not None:
        shown = accept or _ANY_OTHER_KIND
        return StepOutcome(False, NOT_KIND_TEXT.format(accept=shown), tainted=True,
                           owner_text=OWNER_NOT_KIND_TEXT.format(host=host, accept=shown))
    if word == BOX_OFF:
        return _not_put(BOX_OFF_TEXT, OWNER_BOX_OFF_TEXT, host=host)
    return _not_put(FILE_BOX_CHANGED_TEXT, OWNER_FILE_BOX_CHANGED_TEXT, host=host)
