"""Owner, 2026-12-01 (Gela vs Grok on Wizz Air: "it should be generically good"): a cookie or consent notice is closed
by Roost itself before the bot's look, with the privacy-preserving answer (Reject, Only necessary, Close). Roost
never clicks Accept for you; a notice with only Accept stays for the bot. One try per site in a run, nothing while you
hold the computer, and the look says in Roost's own words what it closed."""

from __future__ import annotations

import pytest

from roost.computer_use.consent_close import CLOSED_NOTE, consent_answer
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script

from cu_run_helpers import make_cu_rig, step

_ACCEPT = fake_target("button", "Accept all", 100, 600, tag="button", in_consent=True)
_REJECT = fake_target("button", "Reject all", 300, 600, tag="button", in_consent=True)
_SETTINGS = fake_target("button", "Cookie settings", 500, 600, tag="button", in_consent=True)
_SIGN_IN = fake_target("button", "Sign in", 100, 100, tag="button")
BANNER = script([
    ("banner", FakeScreenState(url="https://shop.example/", title="Shop", text="We use cookies",
                               targets=(_SIGN_IN, _ACCEPT, _SETTINGS, _REJECT), on_click={"Reject all": "clean",
                                                                                         "Accept all": "clean"})),
    ("accept_only", FakeScreenState(url="https://shop.example/", title="Shop", text="We use cookies",
                                    targets=(_SIGN_IN, _ACCEPT), on_click={"Accept all": "clean"})),
    ("stubborn", FakeScreenState(url="https://shop.example/", title="Shop", text="We use cookies",
                                 targets=(_SIGN_IN, _REJECT))),
    ("clean", FakeScreenState(url="https://shop.example/", title="Shop", text="Flights", targets=(_SIGN_IN,))),
])


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def test_the_answer_is_reject_never_accept():
    assert consent_answer([_SIGN_IN, _ACCEPT, _SETTINGS, _REJECT]) == _REJECT
    assert consent_answer([_SIGN_IN, _ACCEPT]) is None
    assert consent_answer([_SIGN_IN]) is None
    outside = fake_target("button", "Reject", 1, 1, tag="button")                 # not in a consent notice
    assert consent_answer([outside]) is None
    framed = fake_target("button", "Reject all", 1, 1, tag="button", in_consent=True, cross_origin_frame=True)
    assert consent_answer([framed]) is None


async def _rig(cfg, state: str):
    rig = await make_cu_rig(cfg, screen=BANNER)
    rig.page.state_name = state
    return rig


async def test_the_look_closes_the_notice_with_reject_first(cfg):
    rig = await _rig(cfg, "banner")
    looked = await step(rig.computer(), "look", picture=False)
    assert [verb for verb, _, _ in rig.desk.inputs][-1] == "click"
    assert rig.page.state_name == "clean"
    assert CLOSED_NOTE.format(label="Reject all") in looked.text
    assert "Cookie notice showing" not in looked.text


async def test_an_accept_only_notice_is_left_for_the_bot(cfg):
    rig = await _rig(cfg, "accept_only")
    looked = await step(rig.computer(), "look", picture=False)
    assert rig.desk.inputs == () and rig.page.state_name == "accept_only"
    assert "Cookie notice showing" in looked.text


async def test_one_try_per_site_in_a_run(cfg):
    rig = await _rig(cfg, "stubborn")
    cu = rig.computer()
    await step(cu, "look", picture=False)
    await step(cu, "look", picture=False)
    assert [verb for verb, _, _ in rig.desk.inputs].count("click") == 1


async def test_nothing_is_clicked_while_you_hold_the_computer(cfg):
    rig = await _rig(cfg, "banner")
    rig.control.take(rig.bot.id)
    await step(rig.computer(), "look", picture=False)
    assert rig.desk.inputs == () and rig.page.state_name == "banner"


def test_only_a_real_cookie_notice_and_never_a_link_away():
    # review, 2026-12-01: an account's "Privacy settings" dialog is not a cookie notice; a Reject that is a link to
    # another site would start a navigation the gate never judged
    privacy = fake_target("button", "Decline", 1, 1, tag="button", in_dialog="Privacy settings")
    assert consent_answer([privacy]) is None
    cookie_dialog = fake_target("button", "Reject all", 1, 1, tag="button", in_dialog="Cookie preferences")
    assert consent_answer([cookie_dialog]) == cookie_dialog
    away = fake_target("link", "Reject", 1, 1, tag="a", in_consent=True, link_host="cmp.example")
    assert consent_answer([away]) is None


async def test_a_covered_reject_is_not_clicked(cfg, monkeypatch):
    rig = await _rig(cfg, "banner")

    async def covered(target):
        return "Newsletter"

    monkeypatch.setattr(rig.page, "covering", covered)
    await step(rig.computer(), "look", picture=False)
    assert rig.desk.inputs == () and rig.page.state_name == "banner"
