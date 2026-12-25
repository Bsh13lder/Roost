"""``use_certificate`` (Vault: certificates C3/C4, docs/plans/2026-12-03-roost-vault-certificates.md): on a page of a
site one of the owner's saved certificates serves, the bot asks on an Ask card in every mode; on the owner's Yes
Roost has the keeper install the certificate in the bot's computer (which the keeper starts fresh first) and opens
the same page again. While it is installed only the browser may be used (security review, 2026-12-03). The model
never sees the key, the file, its password or the bundle. No real model, no Docker."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from roost.approvals.models import ApprovalState
from roost.approvals.rows import with_rows
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.computer_use.cert_use import (
    BROWSER_ONLY_TEXT, CERT_CHANGED_TEXT, CERT_FAILED_TEXT, CERT_LINE, CERT_TOOL, INSTALLED_TEXT, NO_CERT_TEXT,
    REOPEN_FAILED_TEXT, CertKit,
)
from roost.desk import DeskUnavailable, FrontWindow
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import judge_act
from roost.computer_use.tool_specs import cu_tools_for
from roost.config import load_config
from roost.constants import CU_FREE_ACT_TOOLS, CU_TOOLS
from roost.crypto.encryption import decrypt_field, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session, init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.owner_review.rules import may_owner_review
from roost.talk.gate import GateContext
from roost.talk.instructions import SCREEN_PROSE
from roost.talk.plain_steps import _WORDS as PLAIN_WORDS
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import COMPUTER_GROUP, TOOL_GROUPS
from roost.vault.cert_file import open_certificate
from roost.vault.cert_keeper import FakeCertKeeper
from roost.vault.certificates import NewCertificate, VaultCertificateStore
from cert_helpers import HOLDER, ISSUER, P12_PASSWORD, make_p12
from cu_run_helpers import call, ctx, make_cu_rig, run_step, step

HOST = "sede.dgt.gob.es"
URL = f"https://{HOST}/acceso"
_PAGE = script([
    ("login", FakeScreenState(url=URL, title="Acceso", text="Acceder con certificado digital",
                              targets=(fake_target("button", "Certificado", 100, 100, tag="button"),))),
    ("moved", FakeScreenState(url="https://evil.example/acceso", title="Acceso", text="Acceso")),
])


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _rig(cfg, *, sites: tuple[str, ...] = ("gob.es",), message: str | None = None, save: bool = True):
    rig = await make_cu_rig(cfg, message or f"Sign in to {HOST} with my certificate", screen=_PAGE)
    saved = None
    if save:
        opened = open_certificate(make_p12(), P12_PASSWORD)
        saved = await VaultCertificateStore(cfg).save(rig.user_id, NewCertificate("FNMT", sites, opened))
    return rig, saved


def _ctx(mode: str, *, cards: bool = True, tainted: bool = True, auto_review: bool = False) -> GateContext:
    return GateContext(allowed=frozenset(CATALOG), tainted=tainted,
                       approval=ApprovalState(mode, frozenset(), cards, auto_review=auto_review))  # type: ignore[arg-type]


async def _ask(rig, context: GateContext | None = None):
    cu = rig.computer()
    await step(cu, "look")
    return cu, await step(cu, CERT_TOOL, context or ctx())


def _secret_free(rig, *texts: str) -> None:
    for text in texts:
        assert "PRIVATE KEY" not in text and "BEGIN CERTIFICATE" not in text and P12_PASSWORD not in text


@pytest.mark.parametrize("mode", ["ask", "auto_edit", "plan"])
@pytest.mark.parametrize("tainted", [True, False])
async def test_it_always_asks_in_every_mode(cfg, mode, tainted):
    rig, saved = await _rig(cfg)
    _, outcome = await _ask(rig, _ctx(mode, tainted=tainted, auto_review=True))
    card = outcome.parked
    assert card is not None and card.tool == CERT_TOOL and card.floor == "secret"
    assert card.title == f"Use your digital certificate on {HOST}?"
    assert [(row.label, row.value) for row in card.rows] == [
        ("Certificate", f"FNMT · {HOLDER}"), ("Site", HOST), ("Allowed on", "gob.es"),
        ("Until", "the end of this task")]
    assert card.arguments["certificate_id"] == saved.id and not card.session_offer
    assert card.arguments["certificate_sites"] == ["gob.es"]   # hidden: Yes checks the sites are still these
    assert with_rows(card) == card                      # what the card shows is what Yes runs
    _secret_free(rig, repr(card), outcome.text)
    assert rig.desk.open_page_calls == []


async def test_through_the_tool_runner_your_own_chat_in_auto_edit_still_parks(cfg):
    rig, _ = await _rig(cfg)
    runner = rig.tool_runner(mode="auto_edit", user_started=True, tainted=False)
    await run_step(runner, "look")
    text = await run_step(runner, CERT_TOOL)
    assert runner.parked is not None and runner.parked.tool == CERT_TOOL, text


async def test_several_certificates_pick_the_one_used_last(cfg):
    rig, first = await _rig(cfg)
    store = VaultCertificateStore(cfg)
    second = await store.save(rig.user_id, NewCertificate("Work", ("dgt.gob.es",),
                                                          open_certificate(make_p12(), P12_PASSWORD)))
    _, outcome = await _ask(rig)
    assert outcome.parked.arguments["certificate_id"] == first.id     # none used yet: the first saved
    await store.mark_used(rig.user_id, second.id)
    _, outcome = await _ask(rig)
    assert outcome.parked.arguments["certificate_id"] == second.id


async def test_no_certificate_for_the_site_says_where_to_add_one(cfg):
    rig, _ = await _rig(cfg, sites=("seg-social.es",))
    _, outcome = await _ask(rig)
    assert outcome.parked is None
    assert outcome.text == NO_CERT_TEXT.format(host=HOST)
    assert "Settings → Vault: certificates" in outcome.text


async def test_a_site_outside_the_fence_is_refused(cfg):
    rig, _ = await _rig(cfg, message="Please check my bookings on login.example")
    _, outcome = await _ask(rig)
    assert outcome.parked is None and outcome.text.startswith("Refused")


async def test_a_run_that_cannot_show_a_card_is_told_it_needs_your_ok(cfg):
    rig, _ = await _rig(cfg)
    _, outcome = await _ask(rig, ctx(cards=False))
    assert outcome.parked is None and outcome.text == NEEDS_YOUR_OK_TEXT


def _kit(keeper: FakeCertKeeper, lines: list[str], item: str | None = "item-1") -> CertKit:
    async def notice(line: str) -> None:
        lines.append(line)
    return CertKit(keeper=keeper, notice=notice, continue_item=item)


async def _yes(rig, card, keeper: FakeCertKeeper, lines: list[str]):
    cu = rig.computer("card:1", cert=_kit(keeper, lines))
    return await cu.rerun(card)


async def test_yes_installs_and_opens_the_page_again(cfg):
    rig, saved = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    keeper, lines = FakeCertKeeper(), []
    done = await _yes(rig, outcome.parked, keeper, lines)
    assert done.ok, done.text
    assert done.text == INSTALLED_TEXT.format(sites="gob.es")
    assert keeper.installed == {rig.bot.id: ("gob.es",)}
    (made,) = keeper.calls
    assert (made.verb, made.issuer_cn, made.subject_cn) == ("install", ISSUER, HOLDER) and made.p12_size > 0
    assert rig.desk.open_page_calls == [URL]          # the keeper restarted the computer: no browser restart
    store = VaultCertificateStore(cfg)
    install = await store.install_for(rig.user_id, rig.bot.id)
    assert install is not None and install.certificate_id == saved.id and install.clear_after_item_id == "item-1"
    assert (await store.one(rig.user_id, saved.id)).last_used_at is not None
    assert lines == [CERT_LINE.format(host=HOST)]
    _secret_free(rig, done.text, *lines, *rig.lines, repr(keeper), repr(rig.events.frames))


async def test_the_audit_keeps_only_the_site_and_the_certificate_id(cfg):
    rig, saved = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    await _yes(rig, outcome.parked, FakeCertKeeper(), [])
    async with db_session(cfg) as db:
        rows = await (await db.execute("SELECT action, detail FROM audit WHERE user_id = ?",
                                       (rig.user_id,))).fetchall()
    dek = await get_user_dek(cfg, rig.user_id)
    details = " ".join(decrypt_field(row["detail"], dek, user_aad(rig.user_id, "audit:detail")) or ""
                       for row in rows)
    assert any(row["action"] == "certificate_installed" for row in rows)
    assert saved.id in details and HOST in details
    assert HOLDER not in details and "FNMT" not in details
    _secret_free(rig, details)


async def test_a_yes_on_a_page_that_moved_installs_nothing(cfg):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    rig.page._go("moved")
    keeper = FakeCertKeeper()
    done = await _yes(rig, outcome.parked, keeper, [])
    assert not done.ok and done.text == CERT_CHANGED_TEXT
    assert keeper.calls == () and rig.desk.open_page_calls == []
    assert await VaultCertificateStore(cfg).install_for(rig.user_id, rig.bot.id) is None


async def test_a_yes_after_the_certificate_s_sites_widened_installs_nothing(cfg):
    """LOW (security review): the card's Allowed on is what Yes may install, even when the page's site still fits."""
    rig, saved = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    await VaultCertificateStore(cfg).patch(rig.user_id, saved.id, sites=("gob.es", "seg-social.es"))
    keeper = FakeCertKeeper()
    done = await _yes(rig, outcome.parked, keeper, [])
    assert not done.ok and done.text == CERT_CHANGED_TEXT and keeper.calls == ()


async def test_a_yes_after_the_certificate_was_deleted_or_narrowed_installs_nothing(cfg):
    rig, saved = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    store = VaultCertificateStore(cfg)
    await store.patch(rig.user_id, saved.id, sites=("seg-social.es",))
    keeper = FakeCertKeeper()
    done = await _yes(rig, outcome.parked, keeper, [])
    assert not done.ok and done.text == CERT_CHANGED_TEXT and keeper.calls == ()
    await store.delete(rig.user_id, saved.id)
    done = await _yes(rig, outcome.parked, keeper, [])
    assert not done.ok and keeper.calls == ()


@pytest.mark.parametrize("trouble", ["asleep", "fail"])
async def test_a_keeper_that_cannot_install_leaves_no_install_row(cfg, trouble):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    keeper, lines = FakeCertKeeper(), []
    setattr(keeper, trouble, True)
    done = await _yes(rig, outcome.parked, keeper, lines)
    assert not done.ok and done.text == CERT_FAILED_TEXT and lines == []
    assert rig.desk.open_page_calls == []
    assert await VaultCertificateStore(cfg).install_for(rig.user_id, rig.bot.id) is None


async def test_a_yes_without_the_install_kit_runs_nothing(cfg):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()
    done = await rig.computer("card:1").rerun(outcome.parked)
    assert not done.ok and rig.desk.open_page_calls == []


async def test_a_page_that_does_not_open_again_says_so_and_keeps_the_install(cfg, monkeypatch):
    rig, _ = await _rig(cfg)
    cu, outcome = await _ask(rig)
    await cu.close()

    async def broken(url: str):
        raise DeskUnavailable("no")
    monkeypatch.setattr(rig.desk, "open_page", broken)
    done = await _yes(rig, outcome.parked, FakeCertKeeper(), [])
    assert not done.ok and done.text == REOPEN_FAILED_TEXT
    assert await VaultCertificateStore(cfg).install_for(rig.user_id, rig.bot.id) is not None   # removed after the task


async def _loaded(cfg, rig, saved) -> None:
    await VaultCertificateStore(cfg).record_install(rig.user_id, rig.bot.id, saved.id, None)


async def test_while_it_is_loaded_only_the_browser_opens(cfg):
    """HIGH (security review): another app runs as the computer's own user and could export the key."""
    rig, saved = await _rig(cfg)
    await _loaded(cfg, rig, saved)
    cu = rig.computer()
    for app in ("terminal", "files", "images"):
        assert (await step(cu, "open_app", app=app)).text == BROWSER_ONLY_TEXT
    assert rig.desk.opened_apps == ()
    assert (await step(cu, "open_app", app="browser")).text.startswith("Opened the browser")
    assert rig.desk.opened_apps == ("browser",)


async def test_while_it_is_loaded_no_look_or_act_reaches_the_desktop(cfg):
    rig, saved = await _rig(cfg)
    rig.desk.script_front(*(FrontWindow("other"),) * 6)
    cu = rig.computer()
    assert "screen: desktop" in (await step(cu, "look")).text      # before the install: the desktop as before
    screens = len(rig.desk.screens)
    await _loaded(cfg, rig, saved)
    for tool, arguments in (("click", {"x": 600, "y": 500, "expect": "x"}), ("scroll", {"direction": "down"}),
                            ("type", {"text": "pk12util -o key.p12", "expect": "x"}),
                            ("press_key", {"key": "Enter", "expect": "x"}), ("look", {})):
        cu.new_step()
        assert (await step(cu, tool, **arguments)).text == BROWSER_ONLY_TEXT, tool
    assert rig.desk.inputs == () and len(rig.desk.screens) == screens


async def test_without_an_install_the_desktop_works_as_before(cfg):
    rig, _ = await _rig(cfg)
    rig.desk.script_front(FrontWindow("other"))
    cu = rig.computer()
    assert "screen: desktop" in (await step(cu, "look")).text
    assert (await step(cu, "open_app", app="terminal")).text.startswith("Opened Terminal")


def test_it_is_a_free_screen_act_offered_only_to_a_linux_computer_and_never_reviewed():
    assert CERT_TOOL in CU_TOOLS and CERT_TOOL in CU_FREE_ACT_TOOLS
    assert CATALOG[CERT_TOOL].kind == "act"
    assert judge_act(CERT_TOOL, None, ctx(), SiteFence(frozenset({HOST}))).decision == "do"
    assert CERT_TOOL in cu_tools_for(SimpleNamespace(computer="linux"))   # type: ignore[arg-type]
    assert CERT_TOOL not in cu_tools_for(SimpleNamespace(computer="mac_brave"))   # type: ignore[arg-type]
    owner_chat = GateContext(allowed=frozenset(CATALOG), tainted=True, owner_chat=True,
                             approval=ApprovalState("auto_edit", frozenset(), True))  # type: ignore[arg-type]
    assert not may_owner_review(CERT_TOOL, owner_chat, floor="secret")
    assert CERT_TOOL in TOOL_GROUPS[COMPUTER_GROUP].names
    assert PLAIN_WORDS[CERT_TOOL][0] == "computer"


def test_the_bot_is_told_when_to_use_it_and_never_to_ask_for_the_file():
    prose = " ".join(SCREEN_PROSE)
    assert "use_certificate" in prose and "certificado digital" in prose
    assert "never ask the user for the certificate file or its password" in prose.lower()
    assert "certificate" in CATALOG[CERT_TOOL].spec.description


def test_the_tool_takes_no_site_from_the_model():
    assert CATALOG[CERT_TOOL].spec.input_schema.get("properties", {}) == {}
    assert call(CERT_TOOL).arguments == {}
