"""``upload_picture`` (owner, 2026-12-05: Gigs could see the owner's photos but could not add them to an Upwork
portfolio, because a bot never uploads files).

On a page inside the run's site fence, the bot names a file box (a number from its newest look, or none for the box
a click just tried to open: the guards keep the ``Page.fileChooserOpened`` node) and one of the pictures the owner
sent in this chat (1 is the oldest of the newest ``CU_UPLOAD_PICTURES_MAX``; the bot's own screenshots never count).
Owner, 2026-12-06 ("ask only when necessary; one OK for the set"): in a run of your own chat the owner-chat reviewer
(``roost/owner_review/``) judges the upload against your newest own messages; ``fits`` puts it in at once, exactly as
a Yes would, marked "(auto-checked)". Anything else is the Ask card ("Upload your photos to <site>?", the site, the
box and the picture itself). One OK (the reviewer's ``fits`` here, or your Yes on the card, read by the run that
carries on through ``ApprovalState.upload_hosts``) covers your later photos on that same site for the rest of that
run, with no card and no new review; another site asks again. A routine keeps its card, a handoff or room run is told
it needs your OK, and Ask me first, Show me a plan, the browsing "ask first" switch and ``ROOST_OWNER_CHAT_REVIEWER=off``
(for the review) keep every card. Every upload checks the page is still on the same site and the picture still
exists, then Roost (never the model) puts that JPEG into that one ``<input type=file>`` (``roost/desk/file_box.py``):
no file picker opens and no file is written on the computer. The model never sees the bytes or the picture's id. A
``ComputerUse`` mixin; a free screen act (``CU_FREE_ACT_TOOLS``)."""

from __future__ import annotations

import base64
import logging
from typing import Final

from roost.approvals.models import ArgRow, PendingCall, StepOutcome
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.approvals.upload_hosts import UPLOAD_TOOL
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.computer_use import session as loop
from roost.computer_use.look import thumb_for
from roost.computer_use.models import (
    ActResolution, PageTarget, UploadFileIn, UploadIn, resolution_from_json, resolution_to_json,
)
from roost.computer_use.outcome import CuOutcome
from roost.constants import CU_UPLOAD_PICTURES_MAX
from roost.desk.file_box import BOX_OFF, NOT_IMAGES, PUT
from roost.desk.stuck import host_of_url
from roost.media.store import ChatMediaStore, StoredMedia
from roost.owner_review.guard import OwnerReviewPage, OwnerReviewSource
from roost.owner_review.rules import asks_first, may_owner_review
from roost.owner_review.run import may_review_again
from roost.talk.gate import GateContext
from roost.talk.owner_chat import owner_chat_run
from roost.vault.models import normalise_host

logger = logging.getLogger(__name__)

UPLOAD_AUDIT_ACTION: Final = "picture_uploaded"
_FILE: Final = "file"
_JPEG: Final = "image/jpeg"
PICTURE_ROW, SITE_ROW, BOX_ROW = "picture_row", "site", "box"
UPLOAD_ROW_LABELS: Final = {PICTURE_ROW: "Picture", SITE_ROW: "Site", BOX_ROW: "File box"}
UPLOAD_HIDDEN_KEYS: Final = frozenset({"index", "picture", "media_id", "node_id"})
CARD_TITLE: Final = "Upload your photos to {host}?"
CARD_DETAIL: Final = "Allow covers the photos you sent in this chat, on {host}, for this task."
PICTURE_TEXT: Final = "Picture {n} of {count} you sent in this chat"
CHOOSER_BOX_WORDS: Final = "the file box the page just opened"
NO_PICTURES_TEXT: Final = ("The user hasn't sent any pictures in this chat, so there is nothing to upload. Ask them "
                           "to attach the pictures to a message here.")
WHICH_PICTURE_TEXT: Final = ("There are {count} pictures from the user in this chat: give picture as a number from 1 "
                             "(the oldest) to {count}.")
NOT_A_FILE_BOX_TEXT: Final = "Refused: that control is not a file box. Give the number of the page's file box."
NO_FILE_BOX_TEXT: Final = ("Give the file box's number from your newest look, or first click the page's upload "
                           "button and then call upload_picture without a number.")
OFF_FENCE_TEXT: Final = "Refused: {host} is not a site you may use in this task."
BOX_CHANGED_TEXT: Final = ("The page or its file box changed since you asked, so nothing was uploaded. Look, then "
                           "call upload_picture again.")
PICTURE_GONE_TEXT: Final = "That picture is gone from the chat, so nothing was uploaded."
NOT_IMAGES_TEXT: Final = ("That file box doesn't take JPEG pictures, so nothing was uploaded. Tell the user; they "
                          "can upload it themselves with Take control.")
BOX_OFF_TEXT: Final = ("The page's file box is switched off right now (it may still be busy, or full), so nothing was "
                        "uploaded. Look at the page; if it stays off, tell the user.")
# Your own lines under the card when a Yes didn't upload (owner, 2026-12-06: never the bot's tool words).
OWNER_BOX_CHANGED_TEXT: Final = "Nothing was uploaded: the page on {host} changed before the picture went in."
OWNER_BOX_OFF_TEXT: Final = "Nothing was uploaded: the upload box on {host} is switched off right now."
OWNER_NOT_IMAGES_TEXT: Final = "Nothing was uploaded: that upload box on {host} doesn't take JPEG pictures."
OWNER_PICTURE_GONE_TEXT: Final = "Nothing was uploaded: that picture is no longer in this chat."
UPLOADED_TEXT: Final = ("Put the picture into the file box on {host}. Look to check the page took it, then carry "
                        "on (the page may still need you to click Save or Upload).")
UPLOADED_LINE: Final = "Uploaded your picture to {host}"


def _box_words(target: PageTarget | None) -> str:
    words = " ".join((target.visible_text or target.text).split()) if target is not None else ""
    return words or CHOOSER_BOX_WORDS


class PictureUpload:
    """Mixed into ``ComputerUse``: every attribute it reads is the runner's."""

    async def _your_pictures(self) -> tuple[StoredMedia, ...]:
        if not self._run.thread_id:
            return ()
        return await ChatMediaStore(self._run.config).owner_pictures_in(
            self._run.user_id, self._run.thread_id, CU_UPLOAD_PICTURES_MAX)

    async def _upload_picture(self, args: UploadIn, ctx: GateContext) -> CuOutcome:
        """The first call: the box and the picture are found here, the card shows both."""
        await self._ready()
        self._require_hands()
        url = await self._desk.page().url()
        host = normalise_host(host_of_url(url))
        if self._fence is None or not host or not self._fence.allows(host):
            return CuOutcome(OFF_FENCE_TEXT.format(host=host or "this site"))
        pictures = await self._your_pictures()
        if not pictures:
            return CuOutcome(NO_PICTURES_TEXT)
        if args.picture > len(pictures):
            return CuOutcome(WHICH_PICTURE_TEXT.format(count=len(pictures)))
        node_id, target, why = await self._file_box(args)
        if why:
            return CuOutcome(why)
        if ctx.approval is None or not ctx.approval.cards:     # a handoff or room run parks no card
            return CuOutcome(NEEDS_YOUR_OK_TEXT)
        covers = _one_ok_covers(ctx)
        card = self._upload_card(args, pictures[args.picture - 1], len(pictures), node_id, target, url, host,
                                 covers=covers)
        if covers and host in self._upload_hosts | ctx.approval.upload_hosts:
            return await self._upload_now(card)                # one OK covers your photos on this site
        return await self._reviewed_or_card(card, host, ctx)

    async def _reviewed_or_card(self, card: PendingCall, host: str, ctx: GateContext) -> CuOutcome:
        """Your own chat: the owner-chat reviewer; its ``fits`` uploads now and covers this site for the run.
        Anything else (or no review here) is the card."""
        if not may_owner_review(card.tool, ctx, floor=None):
            return CuOutcome("", parked=card)
        key = review_key(card, host)
        source = self._upload_review_source(card, key)
        self._upload_reviewed = (*self._upload_reviewed, key)
        verdict = await self._gate.review_owner_step(self._run.user_id, self._run.bot_id, card.tool,
                                                     _review_arguments(card), ctx, source)
        if verdict.decision == "do" and verdict.step is not None and verdict.step.tool == card.tool:
            self._remember_ok(card, host)
            return await self._upload_now(card, mark=AUTO_REVIEW_MARK)
        if verdict.decision == "never":
            return CuOutcome(verdict.text or NEEDS_YOUR_OK_TEXT)
        return CuOutcome("", parked=card)

    def _remember_ok(self, card: PendingCall, host: str) -> None:
        """A ``fits``: a photo OK covers your photos on this site; a file OK only this file on this site."""
        if card.tool == UPLOAD_TOOL:
            self._upload_hosts = self._upload_hosts | {host}
        else:
            self._file_oks = self._file_oks | {(host, str(card.arguments.get("file_id", "")))}

    def _upload_review_source(self, card: PendingCall, key: str) -> OwnerReviewSource | None:
        """Your newest own messages and the card's step, read only when the review runs; ``None`` (the card) after
        ``OWNER_REVIEW_PER_RUN_MAX`` reviews in this run, or a second review for the same site (photos) or the same
        file on the same site (files)."""
        if not self._run.thread_id or not may_review_again(self._upload_reviewed, key):
            return None
        owner = self._gate.owner_source(self._run.user_id, self._run.thread_id)

        async def read() -> OwnerReviewPage:
            return OwnerReviewPage(await owner(), card)
        return read

    async def _upload_now(self, card: PendingCall, *, mark: str = "") -> CuOutcome:
        """The upload an OK already covers: exactly what the card's Yes runs, here in the run (a picture, or a file
        of the chat's list: ``file_upload.py``)."""
        rerun = self.upload_rerun if card.tool == UPLOAD_TOOL else self.file_rerun
        done = await rerun(card, resolution_from_json(card.act or {}), mark=mark)
        return CuOutcome(done.text, url=await self._desk.page().url(), acted=done.ok)

    async def _file_box(self, args: UploadIn | UploadFileIn) -> tuple[int, PageTarget | None, str]:
        """The file box's node: the look's numbered control, or the input a click just tried to open."""
        if args.index is not None:
            aimed, why = await self._aimed(args)
            if why:
                return 0, None, why
            if aimed is None or aimed.input_type != _FILE or aimed.cross_origin_frame:
                return 0, None, NOT_A_FILE_BOX_TEXT
            return aimed.node_id, aimed, ""
        guards = self._desk.guards() if hasattr(self._desk, "guards") else None
        node = guards.chooser_node() if guards is not None and hasattr(guards, "chooser_node") else None
        return (node, None, "") if isinstance(node, int) and node > 0 else (0, None, NO_FILE_BOX_TEXT)

    def _upload_card(self, args: UploadIn, chosen: StoredMedia, count: int, node_id: int,
                     target: PageTarget | None, url: str, host: str, *, covers: bool) -> PendingCall:
        """Every stored argument is shown or is a fixed hidden key; the picture itself is the card's crop."""
        arguments = {"index": args.index, "picture": args.picture, "media_id": chosen.id, "node_id": node_id,
                     PICTURE_ROW: PICTURE_TEXT.format(n=args.picture, count=count), SITE_ROW: host,
                     BOX_ROW: _box_words(target)}
        rows = tuple(ArgRow(key, label, str(arguments[key])) for key, label in UPLOAD_ROW_LABELS.items())
        # No target in the frozen act: the box's own words must never turn this card into a Send or Pay card
        # (security review, 2026-12-05). Yes checks the site and puts the picture into the stored node only.
        page = ActResolution(tool="click", url=url, host=host, target=None, point=None, covered_by="",
                             nav_host="", commit="send")
        return PendingCall(tool=UPLOAD_TOOL, arguments=arguments, topic="browsing", title=CARD_TITLE.format(host=host),
                           detail=CARD_DETAIL.format(host=host) if covers else "", floor="commit_click", rows=rows, act=resolution_to_json(page),
                           crop=base64.b64encode(thumb_for(chosen.data)).decode("ascii"))

    async def upload_rerun(self, step: PendingCall, stored: ActResolution, *, mark: str = "") -> StepOutcome:
        """Your Yes (or an OK that covers it): the same site on the page, the same picture, then that picture into
        that box. ``mark``: "(auto-checked)" after the owner-chat reviewer's ``fits``."""
        arguments = step.arguments
        host = normalise_host(host_of_url(await self._desk.page().url()))
        site = str(arguments.get(SITE_ROW, "")) or host or "the site"
        if not host or host != str(arguments.get(SITE_ROW, "")) or host != normalise_host(stored.host):
            return _not_put(BOX_CHANGED_TEXT, OWNER_BOX_CHANGED_TEXT.format(host=site))
        data = await ChatMediaStore(self._run.config).owner_jpeg(self._run.user_id, str(arguments.get("media_id")))
        if data is None:
            return StepOutcome(False, PICTURE_GONE_TEXT, owner_text=OWNER_PICTURE_GONE_TEXT)
        node_id = int(arguments.get("node_id") or 0)
        try:
            word = await self._desk.page().put_file(node_id, f"picture-{int(arguments.get('picture') or 1)}.jpg",
                                                    _JPEG, data)
        finally:
            self.state = loop.after_open(self.state)      # the page may have changed: the next act looks first
        if word != PUT:
            route = "numbered box" if arguments.get("index") is not None else "box the click opened"
            logger.warning("upload_picture for bot %s on %s: not put: %s (%s)", self._run.bot_id, host, word, route)
            return _not_put(*_WHY_NOT.get(word, (BOX_CHANGED_TEXT, OWNER_BOX_CHANGED_TEXT)), host=host)
        await self._gate.record_approved(self._run.user_id, self._run.bot_id, UPLOAD_AUDIT_ACTION,
                                         {"site": host, "media_id": arguments.get("media_id")}, reason="approved",
                                         tainted=True)
        line = UPLOADED_LINE.format(host=host)
        await self._announce(f"{line} {mark}" if mark else line)
        logger.info("upload_picture for bot %s on %s: put", self._run.bot_id, host)
        return StepOutcome(True, UPLOADED_TEXT.format(host=host), tainted=True)


def _one_ok_covers(ctx: GateContext, tool: str = UPLOAD_TOOL) -> bool:
    """One OK covers the set only in a run of your own chat whose mode and switches don't keep every card."""
    return owner_chat_run(ctx) and not asks_first(tool, ctx)


def review_key(card: PendingCall, host: str) -> str:
    """What one review covers: a site for photos, one file on a site for files (never the same key for both)."""
    if card.tool == UPLOAD_TOOL:
        return host
    return f"{host} file {card.arguments.get('file_id', '')}"


def _review_arguments(card: PendingCall) -> dict[str, object]:
    """The audit row's arguments: what the card shows (never the picture's id or the box's node)."""
    return {row.key: row.value for row in card.rows}


_WHY_NOT: Final = {NOT_IMAGES: (NOT_IMAGES_TEXT, OWNER_NOT_IMAGES_TEXT), BOX_OFF: (BOX_OFF_TEXT, OWNER_BOX_OFF_TEXT)}


def _not_put(text: str, owner: str, *, host: str = "") -> StepOutcome:
    """Nothing went in: the bot's sentence, and yours under the card."""
    return StepOutcome(False, text, tainted=True, owner_text=owner.format(host=host) if host else owner)
