"""``upload_picture`` (owner, 2026-12-05, after Gigs could not put the owner's photos in an Upwork portfolio): the
bot names a page's file box (a look's number, or the one a click just tried to open) and one of the pictures the
owner sent in this chat; outside your own chat's reviewer (tests/test_picture_upload_review.py, owner 2026-12-06) the
run parks on an Ask card that shows the site, the box and the picture itself, with no Always. Yes puts exactly that
picture into exactly that box on the same site, with no file picker. The model never gets the bytes. No real model,
no Docker."""

from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

from roost.approvals.models import ApprovalState
from roost.approvals.rows import with_rows
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.computer_use.gate_rules import judge_act
from roost.computer_use.picture_upload import (
    BOX_CHANGED_TEXT, BOX_OFF_TEXT, NOT_IMAGES_TEXT, OWNER_BOX_CHANGED_TEXT, OWNER_BOX_OFF_TEXT, OWNER_NOT_IMAGES_TEXT,
    OWNER_PICTURE_GONE_TEXT, NO_FILE_BOX_TEXT, NO_PICTURES_TEXT, NOT_A_FILE_BOX_TEXT, UPLOAD_TOOL, UPLOADED_TEXT,
    WHICH_PICTURE_TEXT,
)
from roost.computer_use.resolve import FILE_PICKER_TEXT
from roost.computer_use.texts import CHOOSER_NOTE
from roost.config import load_config
from roost.constants import CU_CROP_MAX_BYTES, CU_FREE_ACT_TOOLS, CU_TOOLS
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.media.process import CleanPicture
from roost.media.store import ChatMediaStore
from roost.talk.gate import GateContext
from roost.talk.store import TalkStore
from roost.talk.instructions import SCREEN_PROSE
from roost.talk.plain_steps import _WORDS as PLAIN_WORDS
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import COMPUTER_GROUP, TOOL_GROUPS
from cu_run_helpers import ctx, make_cu_rig, run_step, step

HOST = "upwork.com"
WWW = f"www.{HOST}"
URL = f"https://{WWW}/freelancers/settings/portfolio"
FILE_BOX = fake_target("field", "Upload image", 100, 200, tag="input", input_type="file", editable=False)
BUTTON = fake_target("button", "Save", 100, 300, tag="button")
_PAGE = script([
    ("form", FakeScreenState(url=URL, title="Portfolio", text="Add a portfolio item", targets=(FILE_BOX, BUTTON))),
    ("moved", FakeScreenState(url="https://evil.example/upload", title="Upload", text="Upload",
                              targets=(FILE_BOX,))),
])


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _jpeg(colour: str) -> CleanPicture:
    out = io.BytesIO()
    Image.new("RGB", (900, 600), colour).save(out, "JPEG")
    return CleanPicture(out.getvalue(), 900, 600)


async def _rig(cfg, *, pictures: int = 2, source: str = "you"):
    rig = await make_cu_rig(cfg, f"Add my photos to my portfolio on {WWW}", screen=_PAGE)
    store = ChatMediaStore(cfg)
    sent = await TalkStore(cfg).add_message(rig.user_id, rig.thread_id, "user", "here are the photos")
    added = [await store.add(rig.user_id, rig.thread_id, _jpeg(c), source=source,  # type: ignore[arg-type]
                             message_id=sent.id) for c in ("red", "blue", "green")[:pictures]]
    return rig, [a["id"] for a in added]


def _ctx(mode: str, *, cards: bool = True, tainted: bool = True) -> GateContext:
    return GateContext(allowed=frozenset(CATALOG), tainted=tainted,
                       approval=ApprovalState(mode, frozenset(), cards, auto_review=True))  # type: ignore[arg-type]


async def _ask(rig, context: GateContext | None = None, **arguments):
    cu = rig.computer()
    await step(cu, "look")
    return cu, await step(cu, UPLOAD_TOOL, context or ctx(), **({"index": 1, "picture": 2} | arguments))


def test_it_is_a_free_screen_act_in_the_computer_group():
    assert UPLOAD_TOOL in CU_TOOLS and UPLOAD_TOOL in CU_FREE_ACT_TOOLS
    assert CATALOG[UPLOAD_TOOL].kind == "act"
    assert UPLOAD_TOOL in TOOL_GROUPS[COMPUTER_GROUP].names
    assert UPLOAD_TOOL in PLAIN_WORDS and any(UPLOAD_TOOL in text for text in SCREEN_PROSE)
    assert judge_act(UPLOAD_TOOL, None, ctx(), None).decision == "do"     # the tool parks its own card


def test_the_old_refusals_now_point_at_upload_picture():
    assert UPLOAD_TOOL in FILE_PICKER_TEXT and UPLOAD_TOOL in CHOOSER_NOTE


@pytest.mark.parametrize("mode", ["ask", "auto_edit", "plan"])
@pytest.mark.parametrize("tainted", [True, False])
async def test_outside_your_own_chat_it_asks_in_every_mode_and_shows_the_picture(cfg, mode, tainted):
    rig, ids = await _rig(cfg)
    _, outcome = await _ask(rig, _ctx(mode, tainted=tainted))
    card = outcome.parked
    assert card is not None and card.tool == UPLOAD_TOOL and card.floor == "commit_click"
    assert card.title == f"Upload your photos to {HOST}?" and card.detail == ""
    assert [(row.label, row.value) for row in card.rows] == [
        ("Picture", "Picture 2 of 2 you sent in this chat"), ("Site", HOST), ("File box", "Upload image")]
    assert card.arguments["media_id"] == ids[1] and not card.session_offer
    assert with_rows(card) == card                      # what the card shows is what Yes runs
    thumb = base64.b64decode(card.crop or "")
    assert thumb[:2] == b"\xff\xd8" and len(thumb) <= CU_CROP_MAX_BYTES
    assert Image.open(io.BytesIO(thumb)).getpixel((5, 5))[2] > 200   # the blue one: picture 2
    assert rig.page.put_files == ()
    assert "base64" not in outcome.text and ids[1] not in outcome.text


async def test_through_the_tool_runner_your_own_chat_in_ask_me_first_still_parks(cfg):
    rig, _ = await _rig(cfg)
    runner = rig.tool_runner(mode="ask", user_started=True, tainted=False)
    await run_step(runner, "look")
    text = await run_step(runner, UPLOAD_TOOL, index=1, picture=1)
    assert runner.parked is not None and runner.parked.tool == UPLOAD_TOOL, text


async def test_no_pictures_from_you_in_this_chat_says_so(cfg):
    rig, _ = await _rig(cfg, source="bot")             # the bot's own screenshots are never uploaded
    _, outcome = await _ask(rig, picture=1)
    assert outcome.parked is None and outcome.text == NO_PICTURES_TEXT


async def test_a_picture_number_out_of_range_lists_how_many_there_are(cfg):
    rig, _ = await _rig(cfg)
    _, outcome = await _ask(rig, picture=3)
    assert outcome.parked is None and outcome.text == WHICH_PICTURE_TEXT.format(count=2)


async def test_a_control_that_is_no_file_box_is_refused(cfg):
    rig, _ = await _rig(cfg)
    _, outcome = await _ask(rig, index=2)
    assert outcome.parked is None and outcome.text == NOT_A_FILE_BOX_TEXT


async def test_without_an_index_and_no_file_picker_asked_for_it_says_what_to_do(cfg):
    rig, _ = await _rig(cfg)
    cu = rig.computer()
    await step(cu, "look")
    outcome = await step(cu, UPLOAD_TOOL, ctx(), picture=1)
    assert outcome.parked is None and outcome.text == NO_FILE_BOX_TEXT


async def test_without_an_index_it_uses_the_file_box_a_click_just_opened(cfg):
    rig, ids = await _rig(cfg)
    rig.desk.fake_guards.chooser_node_id = FILE_BOX.node_id      # Page.fileChooserOpened named this input
    cu = rig.computer()
    await step(cu, "look")
    outcome = await step(cu, UPLOAD_TOOL, ctx(), picture=1)
    card = outcome.parked
    assert card is not None and card.arguments["node_id"] == FILE_BOX.node_id
    assert card.arguments["media_id"] == ids[0]


async def test_a_site_outside_the_fence_is_refused(cfg):
    rig = await make_cu_rig(cfg, "Please look at my bookings on other.example", screen=_PAGE)
    sent = await TalkStore(cfg).add_message(rig.user_id, rig.thread_id, "user", "photo")
    await ChatMediaStore(cfg).add(rig.user_id, rig.thread_id, _jpeg("red"), source="you", message_id=sent.id)
    _, outcome = await _ask(rig, picture=1)
    assert outcome.parked is None and outcome.text.startswith("Refused")


async def test_a_run_that_cannot_show_a_card_is_told_it_needs_your_ok(cfg):
    rig, _ = await _rig(cfg)
    _, outcome = await _ask(rig, ctx(cards=False))
    assert outcome.parked is None and outcome.text == NEEDS_YOUR_OK_TEXT


async def test_yes_puts_exactly_that_picture_into_that_box(cfg):
    rig, ids = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert done.ok, done.text
    assert done.text == UPLOADED_TEXT.format(host=HOST)
    ((node_id, name, size),) = rig.page.put_files
    expected = await ChatMediaStore(cfg).jpeg(rig.user_id, ids[1])
    assert node_id == FILE_BOX.node_id and name.endswith(".jpg") and size == len(expected or b"")


async def test_a_yes_on_a_page_that_moved_uploads_nothing(cfg):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    rig.page._go("moved")
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and done.text == BOX_CHANGED_TEXT and rig.page.put_files == ()
    assert done.owner_text == OWNER_BOX_CHANGED_TEXT.format(host=HOST)   # your line never names a tool


async def test_a_yes_after_the_picture_was_deleted_uploads_nothing(cfg):
    rig, ids = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    from roost.db.connection import db_session
    async with db_session(cfg) as db:
        await db.execute("DELETE FROM chat_media WHERE id = ?", (ids[1],))
        await db.commit()
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and rig.page.put_files == () and done.owner_text == OWNER_PICTURE_GONE_TEXT


async def test_a_yes_whose_box_is_no_longer_a_file_box_uploads_nothing(cfg):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    rig.page.file_boxes_work = False                     # the page swapped the node for something else
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and done.text == BOX_CHANGED_TEXT


async def test_only_your_sent_still_pictures_are_numbered_and_another_users_are_never_found(cfg):
    rig, ids = await _rig(cfg, pictures=2)
    store = ChatMediaStore(cfg)
    sent = await TalkStore(cfg).add_message(rig.user_id, rig.thread_id, "user", "a video")
    await store.add(rig.user_id, rig.thread_id, _jpeg("green"), source="you", group="video", message_id=sent.id)
    await store.add(rig.user_id, rig.thread_id, _jpeg("green"), source="you")            # loose: never sent
    await store.add(rig.user_id, rig.thread_id, _jpeg("green"), source="bot", message_id=sent.id)
    found = await store.owner_pictures_in(rig.user_id, rig.thread_id, 12)
    assert [m.id for m in found] == ids
    assert [m.id for m in await store.owner_pictures_in(rig.user_id, rig.thread_id, 1)] == ids[-1:]
    assert await store.owner_jpeg("someone-else", ids[0]) is None
    assert await store.owner_pictures_in("someone-else", rig.thread_id, 12) == ()


async def test_a_box_whose_words_say_send_or_pay_never_makes_a_send_or_pay_card(cfg):
    """Security review (2026-12-05): the page labels its file input; the card stays an upload card."""
    from roost.approvals.send_card import is_send_step
    from roost.payments.pay_card import _card_spend
    from dataclasses import replace
    rig, _ = await _rig(cfg)
    _, outcome = await _ask(rig)
    card = outcome.parked
    assert card is not None and card.act is not None and card.act.get("target") is None
    assert not is_send_step(card) and not _card_spend(card)
    send_box = replace(FILE_BOX, text="Send", money="card", form_has_card=True)   # even a stored target that says so
    act = {**card.act, "target": resolution_to_json_target(send_box)}
    assert not is_send_step(replace(card, act=act)) and not _card_spend(replace(card, act=act))


async def test_a_box_that_refuses_jpegs_says_so(cfg, monkeypatch):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()

    async def png_only(node_id, name, mime, data):
        return "not_images"
    monkeypatch.setattr(rig.page, "put_file", png_only)
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and done.text == NOT_IMAGES_TEXT
    assert done.owner_text == OWNER_NOT_IMAGES_TEXT.format(host=HOST)


async def test_a_switched_off_box_says_so_to_the_bot_and_to_you(cfg, monkeypatch):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()

    async def off(node_id, name, mime, data):
        return "box_off"
    monkeypatch.setattr(rig.page, "put_file", off)
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and done.text == BOX_OFF_TEXT
    assert done.owner_text == OWNER_BOX_OFF_TEXT.format(host=HOST)
    for line in (OWNER_BOX_CHANGED_TEXT, OWNER_BOX_OFF_TEXT, OWNER_NOT_IMAGES_TEXT, OWNER_PICTURE_GONE_TEXT):
        assert "upload_picture" not in line and "call" not in line


def resolution_to_json_target(target):
    from roost.computer_use.models import ActResolution, resolution_to_json
    r = ActResolution(tool="click", url="https://x.test/", host="x.test", target=target, point=None, covered_by="",
                      nav_host="", commit="send")
    return resolution_to_json(r)["target"]
