"""Owner, 2026-12-24: an Allow given late still counts. Of ten Allows given more than 30 minutes after the card, eight
didn't run: a routine had moved the bot's browser to another tab or page, or the button had shifted a little. Now the
re-run goes back first: the tab that still shows the card's page, else (nothing typed, no dialog) the page opened again
in a tab of its own; then the same button, once, even where it moved, when it was and is the only one like it."""

from __future__ import annotations

from dataclasses import asdict, replace

import pytest

from roost.computer_use.careful_words import needs_your_card
from roost.computer_use.find_again import again_for, only_one, pays_by_card, unused
from roost.computer_use.models import Box, resolution_from_json
from roost.computer_use.run_tabs import RunTabs
from roost.computer_use.texts import CHANGED_TEXT
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.cdp import CdpReplyError
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.desk.page_again import USED, PageUse
from roost.desk.page_targets import CdpPageDriver
from roost.desk.tabs import bring_up_page_tab

from cu_page_helpers import FakeCdp, session_of
from cu_run_helpers import make_cu_rig, step

URL = "https://shop.example/offer?id=7"
ADD = fake_target("button", "Add milestone", 450, 200, tag="button")
BUY = replace(fake_target("button", "Buy for $12", 450, 260, tag="button"), money="currency", money_amount="$12")
SEND = fake_target("button", "Send", 450, 320, tag="button")
DELETE = fake_target("button", "Delete", 450, 380, tag="button")
_CLICKS = {"Add milestone": "done", "Buy for $12": "done", "Buy for $90": "done", "Send": "done", "Delete": "done"}


def _state(*targets, url: str = URL, text: str = "Offer for Ana", **over) -> FakeScreenState:
    return FakeScreenState(url=url, title="Offer", targets=targets, text=text,
                           on_click={t.text: "done" for t in targets if t.text in _CLICKS}, **over)


def _moved(target, dy: int = 60, node: int | None = None):
    box = target.box
    return replace(target, box=Box(box.x, box.y + dy, box.width, box.height), node_id=node or target.node_id)


def _screen(*first, **others) -> dict:
    return script([("offer", _state(*first)), *others.items(),
                   ("elsewhere", FakeScreenState(url="https://shop.example/news", title="News", text="News")),
                   ("done", FakeScreenState(url="https://shop.example/ok", title="Done", text="Done"))])


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


async def _parked(cfg, screen, words: str, **over):
    rig = await make_cu_rig(cfg, screen=screen)
    cu = rig.computer()
    await step(cu, "look")
    outcome = await step(cu, "click", target={"text": words}, expect="it opens", **over)
    assert outcome.parked is not None, outcome.text
    await cu.close()
    return rig, outcome.parked


async def _allow(rig, parked):
    return await rig.computer("card:1").rerun(parked)


def _clicks(rig) -> int:
    return sum(1 for verb, *_ in rig.desk.inputs if verb == "click")


def _reopens(rig, monkeypatch, state: str) -> list[str]:
    """Opening an address shows ``state``."""
    opened: list[str] = []

    async def open_page(url: str):
        opened.append(url)
        rig.page.state_name = state

    monkeypatch.setattr(rig.desk, "open_page", open_page)
    return opened


# --- the button moved on the same page --------------------------------------------------------------------------


@pytest.mark.parametrize("target, again", [(ADD, "reopen"), (BUY, "here")])
async def test_a_button_that_only_moved_is_clicked_once(cfg, target, again):
    rig, parked = await _parked(cfg, _screen(target, moved=_state(_moved(target, node=901))), target.text)
    assert resolution_from_json(parked.act).again == again
    rig.page.state_name = "moved"
    done = await _allow(rig, parked)
    assert done.ok and rig.page.state_name == "done" and _clicks(rig) == 1


async def test_a_moved_button_with_a_twin_is_not_guessed(cfg):
    twins = _state(_moved(ADD, 60, 901), _moved(ADD, 160, 902))
    rig, parked = await _parked(cfg, _screen(ADD, twins=twins), "Add milestone")
    rig.page.state_name = "twins"
    done = await _allow(rig, parked)
    assert not done.ok and done.text == CHANGED_TEXT and _clicks(rig) == 0


async def test_one_of_several_when_the_card_was_made_is_never_found_again(cfg):
    first = _state(ADD, _moved(ADD, 100, 902))
    screen = script([("offer", first), ("one", _state(_moved(ADD, 100, 902))),
                     ("done", FakeScreenState(url="https://shop.example/ok", title="Done", text="Done"))])
    rig, parked = await _parked(cfg, screen, "Add milestone")
    assert resolution_from_json(parked.act).again == ""
    rig.page.state_name = "one"
    done = await _allow(rig, parked)
    assert not done.ok and done.text == CHANGED_TEXT and _clicks(rig) == 0


async def test_another_price_asks_again(cfg):
    dearer = replace(_moved(BUY), text="Buy for $90", money_amount="$90")
    around = replace(_moved(BUY), money_amount="$12 · $90")
    rig, parked = await _parked(cfg, _screen(BUY, dearer=_state(dearer), around=_state(around)), "Buy for $12")
    for state in ("dearer", "around"):
        rig.page.state_name = state
        done = await _allow(rig, parked)
        assert not done.ok and done.text == CHANGED_TEXT and _clicks(rig) == 0


@pytest.mark.parametrize("target", [SEND, DELETE])
async def test_a_send_or_delete_that_moved_asks_again(cfg, target):
    rig, parked = await _parked(cfg, _screen(target, moved=_state(_moved(target))), target.text)
    assert resolution_from_json(parked.act).again == ""
    rig.page.state_name = "moved"
    done = await _allow(rig, parked)
    assert not done.ok and done.text == CHANGED_TEXT and _clicks(rig) == 0


# --- the page is no longer in front -----------------------------------------------------------------------------


async def test_the_tab_that_still_shows_the_page_comes_back_first(cfg, monkeypatch):
    rig, parked = await _parked(cfg, _screen(SEND), "Send")                # any class: it is the untouched page
    rig.desk.fake_tabs.add("OFFER", URL, "Offer")
    rig.page.state_name = "elsewhere"
    real = rig.desk.switch_tab

    async def switch_tab(target_id: str) -> None:
        await real(target_id)
        rig.page.state_name = "offer"

    monkeypatch.setattr(rig.desk, "switch_tab", switch_tab)
    opened = _reopens(rig, monkeypatch, "offer")
    done = await _allow(rig, parked)
    assert done.ok and rig.desk.fake_tabs.switched[-1] == "OFFER" and opened == []
    assert rig.page.state_name == "done" and _clicks(rig) == 1


async def test_a_page_that_is_gone_is_opened_again_in_its_own_tab(cfg, monkeypatch):
    rig, parked = await _parked(cfg, _screen(ADD, again=_state(_moved(ADD, 0, 901))), "Add milestone")
    rig.page.state_name = "elsewhere"
    opened = _reopens(rig, monkeypatch, "again")
    done = await _allow(rig, parked)
    assert done.ok and opened == [URL] and rig.page.state_name == "done" and _clicks(rig) == 1
    assert any(tab.target_id.startswith("NEW") for tab in await rig.desk.tabs())   # not over the page in front


async def test_a_page_that_comes_back_different_asks_again(cfg, monkeypatch):
    rig, parked = await _parked(cfg, _screen(ADD, login=_state(BUY, url="https://shop.example/login")), "Add milestone")
    rig.page.state_name = "elsewhere"
    opened = _reopens(rig, monkeypatch, "login")
    done = await _allow(rig, parked)
    assert not done.ok and done.text == CHANGED_TEXT and opened == [URL] and _clicks(rig) == 0


@pytest.mark.parametrize("target", [SEND, DELETE, BUY, replace(ADD, in_dialog="New offer")])
async def test_a_send_a_delete_a_purchase_or_a_dialogs_button_never_reloads_the_page(cfg, monkeypatch, target):
    first = _state(target, dialog=target.in_dialog)
    screen = script([("offer", first), *list(_screen().items())[1:]])
    rig, parked = await _parked(cfg, screen, target.text)
    rig.page.state_name = "elsewhere"
    opened = _reopens(rig, monkeypatch, "offer")
    done = await _allow(rig, parked)
    assert not done.ok and done.text == CHANGED_TEXT and opened == [] and _clicks(rig) == 0


async def test_text_typed_on_the_page_is_never_reloaded_away(cfg, monkeypatch):
    note = fake_target("field", "Note", 100, 100, width=300, tag="input", input_type="text")
    rig = await make_cu_rig(cfg, screen=_screen(note, ADD))
    cu = rig.computer()
    await step(cu, "look")
    await step(cu, "click", target={"text": "Note"}, expect="focus")
    await step(cu, "type", text="blue wool socks", expect="typed")
    parked = (await step(cu, "click", target={"text": "Add milestone"}, expect="it opens")).parked
    await cu.close()
    assert parked is not None and resolution_from_json(parked.act).again == "here"
    rig.page.state_name = "elsewhere"
    opened = _reopens(rig, monkeypatch, "offer")
    done = await _allow(rig, parked)
    assert not done.ok and opened == []


async def test_the_reason_it_did_not_match_is_logged_as_a_fixed_word(cfg, caplog):
    rig, parked = await _parked(cfg, _screen(SEND, moved=_state(_moved(SEND))), "Send")
    rig.page.state_name = "moved"
    with caplog.at_level("INFO"):
        await _allow(rig, parked)
    assert any("did not match: place" in record.getMessage() for record in caplog.records)


# --- the live page: every control, and one scrolled into view ---------------------------------------------------


def _below_the_fold():
    page = {"url": URL, "title": "Offer", "viewport": [1000, 600], "hits": {},
            "dom": {"id": 1, "tag": "html", "attrs": {}, "children": [
                {"id": 2, "tag": "button", "attrs": {}, "children": [{"id": 12, "text": "Add"}]},
                {"id": 3, "tag": "button", "attrs": {}, "children": [{"id": 13, "text": "Add"}]},
                {"id": 4, "tag": "button", "attrs": {}, "children": [{"id": 14, "text": "Hidden"}]}]},
            "ax": [{"role": "button", "name": "Add", "backend": 2}, {"role": "button", "name": "Add", "backend": 3},
                   {"role": "button", "name": "Hidden", "backend": 4}],
            "boxes": {"2": [10, 10, 80, 30], "3": [10, 900, 80, 30]}}
    return FakeCdp(page)


async def test_every_drawn_control_counts_in_view_or_not():
    page = CdpPageDriver(session_of(_below_the_fold()), read_facts=None)
    assert [t.node_id for t in await page.targets()] == [2]
    assert sorted(t.node_id for t in await page.everywhere()) == [2, 3]
    first = (await page.targets())[0]
    assert await only_one(page, first) is None                      # the second one is only out of view


async def test_a_control_is_scrolled_into_view_or_not_at_all(monkeypatch):
    client = _below_the_fold()
    page = CdpPageDriver(session_of(client), read_facts=None)
    assert await page.bring_into_view(3) is True
    assert ("DOM.scrollIntoViewIfNeeded", {"backendNodeId": 3}) in client.calls

    def refuse(params):
        raise CdpReplyError("Node is detached from document")

    monkeypatch.setattr(client, "_DOM_scrollIntoViewIfNeeded", refuse, raising=False)
    assert await page.bring_into_view(3) is False


async def test_only_the_very_same_address_is_the_cards_tab(cfg):
    rig = await make_cu_rig(cfg)
    rig.desk.fake_tabs.add("OTHER", "https://shop.example/offer?id=8", "Offer")
    assert await bring_up_page_tab(rig.desk, URL) is False
    rig.desk.fake_tabs.add("OFFER", f"{URL}#terms", "Offer")
    assert await bring_up_page_tab(rig.desk, URL) is True and rig.desk.fake_tabs.mine == "OFFER"
    assert await bring_up_page_tab(rig.desk, "") is False


async def test_the_card_form_is_never_looked_for_elsewhere():
    pay = resolution_from_json({"tool": "click", "url": URL, "host": "shop.example",
                                "target": asdict(replace(BUY, money="card")), "point": [500, 278], "covered_by": "",
                                "nav_host": "", "commit": "spend"})
    assert pays_by_card(pay.target) and await again_for(None, pay, aimed=True, clean=True) == ""


# --- the review of 2026-12-24 -------------------------------------------------------------------------------------


async def test_the_same_button_beside_someone_else_is_never_clicked(cfg, monkeypatch):
    other = _state(_moved(ADD, 60, 901), text="Offer for Boris")
    rig, parked = await _parked(cfg, _screen(ADD, other=other), "Add milestone")
    rig.page.state_name = "other"
    assert (await _allow(rig, parked)).text == CHANGED_TEXT and _clicks(rig) == 0
    rig.page.state_name = "elsewhere"
    assert _reopens(rig, monkeypatch, "other") == []
    assert (await _allow(rig, parked)).text == CHANGED_TEXT and _clicks(rig) == 0


@pytest.mark.parametrize("words, over", [
    ("Withdraw funds", {}), ("Transfer", {}), ("Release", {}), ("Deposit", {}), ("Start free trial", {}),
    ("Close my account", {}), ("Reset password", {}), ("Logout", {}), ("Go", {"in_dialog": "Change your password"}),
    ("Erase", {}), ("Trash", {}), ("Clear chat", {}), ("Yes", {"in_dialog": "Clear chat?"}), ("Block", {}),
    ("Go", {"visible_text": "ic-phone"}), ("Phone", {}), ("Start video", {}), ("Videollamar", {}),
    ("Join", {"in_dialog": "Video chat"}), ("Vaciar chat", {}), ("Retirar fondos", {}),
])
def test_careful_words_keep_your_card(words, over):
    assert needs_your_card(fake_target("button", words, 10, 10, tag="button", **over))


@pytest.mark.parametrize("words", ["+ Add milestone", "Communities", "Frobnicate", "Next week"])
def test_plain_words_do_not(words):
    assert not needs_your_card(fake_target("button", words, 10, 10, tag="button"))


def test_a_page_is_unused_when_nobody_touched_it_or_it_loaded_after_the_last_input():
    assert unused(PageUse(False, False, 10.0, 20.0), None, 0)
    assert unused(PageUse(True, False, 30.0, 40.0), (20.0, 1), 1)           # a same-site link brought it
    assert not unused(PageUse(True, False, 30.0, 40.0), None, 0)            # another run, or you, used it
    assert not unused(PageUse(True, False, 30.0, 40.0), (20.0, 1), 2)       # you took control since
    assert not unused(PageUse(True, False, 10.0, 40.0), (20.0, 1), 1)       # a click on this very page
    assert not unused(PageUse(False, True, 30.0, 40.0), (20.0, 1), 1)       # a box holds text
    assert not unused(USED, (20.0, 1), 1)


async def test_a_page_an_earlier_run_used_is_never_loaded_again(cfg, monkeypatch):
    note = fake_target("field", "Note", 100, 100, width=300, tag="input", input_type="text")
    rig = await make_cu_rig(cfg, screen=_screen(note, ADD))
    first = rig.computer("run-0")
    await step(first, "look")
    await step(first, "click", target={"text": "Note"}, expect="focus")
    await first.close()
    cu = rig.computer("run-1")
    await step(cu, "look")
    parked = (await step(cu, "click", target={"text": "Add milestone"}, expect="it opens")).parked
    await cu.close()
    assert resolution_from_json(parked.act).again == "here"
    clicks, opened = _clicks(rig), _reopens(rig, monkeypatch, "offer")
    rig.page.state_name = "elsewhere"
    assert not (await _allow(rig, parked)).ok and opened == [] and _clicks(rig) == clicks


async def test_a_yes_that_misses_puts_the_front_tab_back_and_never_closes_it(cfg, monkeypatch):
    rig, parked = await _parked(cfg, _screen(ADD, login=_state(BUY, url="https://shop.example/login")), "Add milestone")
    rig.page.state_name = "elsewhere"
    _reopens(rig, monkeypatch, "login")
    assert not (await _allow(rig, parked)).ok
    tabs = await rig.desk.tabs()
    assert [tab.target_id for tab in tabs if tab.mine] == [rig.desk.fake_tabs.BOT]
    assert not any(tab.target_id.startswith("NEW") for tab in tabs)          # the page it opened is tidied up


async def test_a_tab_left_alone_is_never_closed(cfg):
    class Book:
        def earlier(self) -> frozenset[str]:
            return frozenset({"BOT"})

        def keep(self, ids: frozenset[str]) -> None:
            return None

    rig = await make_cu_rig(cfg)
    for left, still_open in ((None, False), ("BOT", True)):
        if left:
            rig = await make_cu_rig(cfg, username="bob")
        rig.desk.fake_tabs.add("CARD", URL, "Offer")
        run = RunTabs(rig.desk, held=lambda: False, book=Book())
        await run.snapshot()
        await rig.desk.switch_tab("CARD")
        run.leave(left)
        await run.cleanup()
        assert any(tab.target_id == "BOT" for tab in await rig.desk.tabs()) is still_open


async def test_nothing_is_switched_or_opened_once_you_took_the_computer(cfg, monkeypatch):
    rig, parked = await _parked(cfg, _screen(ADD), "Add milestone")
    rig.page.state_name = "elsewhere"
    opened = _reopens(rig, monkeypatch, "offer")
    real = rig.page.find

    async def taken(*args):
        monkeypatch.setattr(rig.control, "epoch", lambda _bot: 99)
        return await real(*args)

    monkeypatch.setattr(rig.page, "find", taken)
    done = await _allow(rig, parked)
    assert not done.ok and opened == [] and rig.desk.fake_tabs.switched == () and _clicks(rig) == 0


async def test_the_words_around_a_button_tell_one_row_from_another():
    def page(name: str) -> CdpPageDriver:
        row = {"id": 2, "tag": "div", "attrs": {}, "children": [
            {"id": 5, "text": name}, {"id": 3, "tag": "button", "attrs": {}, "children": [{"id": 13, "text": "Follow"}]}]}
        return CdpPageDriver(session_of(FakeCdp({
            "url": URL, "title": "", "viewport": [1000, 600], "hits": {}, "boxes": {"3": [10, 10, 80, 30]},
            "dom": {"id": 1, "tag": "html", "attrs": {}, "children": [row]},
            "ax": [{"role": "button", "name": "Follow", "backend": 3}]})), read_facts=None)
    ana, boris, nobody = page("Ana"), page("Boris"), page("")
    assert await ana.around(3) == await page("Ana").around(3) != await boris.around(3)
    assert await nobody.around(3) == ""


async def test_page_use_reads_the_browsers_answer_or_counts_as_used(monkeypatch):
    client = _below_the_fold()
    page = CdpPageDriver(session_of(client), read_facts=None)
    assert await page.use() == USED                                    # no frame to read in
    monkeypatch.setattr(client, "_Page_getFrameTree", lambda p: {"frameTree": {"frame": {"id": "F"}}}, raising=False)
    monkeypatch.setattr(client, "_Page_createIsolatedWorld", lambda p: {"executionContextId": 7}, raising=False)
    monkeypatch.setattr(client, "_Runtime_evaluate", lambda p: {"result": {"value": [False, False, 5, 9]}}, raising=False)
    assert await page.use() == PageUse(False, False, 5.0, 9.0)
    monkeypatch.setattr(client, "_Runtime_evaluate", lambda p: {"result": {"value": "?"}}, raising=False)
    assert await page.use() == USED
