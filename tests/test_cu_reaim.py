"""Owner, 2026-12-01 ("I don't mind speed if the steps are accurate"): a page that redraws itself between a look and
an act (Wizz Air did, twice) gives the control a new node. When the numbered control is gone but the same page shows
exactly one control that is the same in every way the gate reads (kind, label, link, form, dialog), the act aims at
that one. None, several, a changed one or another address still refuse with "Look again"."""

from __future__ import annotations

from dataclasses import replace

import pytest

from roost.computer_use.runner import STALE_MARK_TEXT
from roost.config import load_config
from roost.db.connection import init_db

from cu_run_helpers import make_cu_rig, step

_NEW_NODE = 987_654


@pytest.fixture
async def rig():
    config = load_config()
    await init_db(config)
    return await make_cu_rig(config)


def _redraw(rig, monkeypatch, *, twins: int = 1, label: str | None = None) -> None:
    """The page drew its controls again: every node is new, and "Jobs" shows ``twins`` times."""
    original_targets = rig.page.targets

    async def targets():
        live = await original_targets()
        out = []
        for target in live:
            if target.text != "Jobs":
                out.append(target)
                continue
            out += [replace(target, node_id=_NEW_NODE + i, text=label or target.text) for i in range(twins)]
        return out

    async def target_for(node_id: int):
        return next((t for t in await targets() if t.node_id == node_id), None)

    async def has_node(node_id: int) -> bool:
        return any(t.node_id == node_id for t in await targets())

    monkeypatch.setattr(rig.page, "targets", targets)
    monkeypatch.setattr(rig.page, "target_for", target_for)
    monkeypatch.setattr(rig.page, "has_node", has_node)


async def test_a_redrawn_control_is_found_again_and_clicked(rig, monkeypatch):
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch)
    done = await step(cu, "click", index=2, expect="the jobs list shows")
    assert rig.page.state_name == "jobs" and "Clicked 'Jobs'" in rig.lines
    assert done.text != STALE_MARK_TEXT.format(index=2)


async def test_two_twins_still_refuse(rig, monkeypatch):
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch, twins=2)
    assert (await step(cu, "click", index=2, expect="x")).text.startswith(STALE_MARK_TEXT.format(index=2))
    assert rig.desk.inputs == ()


async def test_a_relabelled_control_still_refuses(rig, monkeypatch):
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch, label="Delete account")
    assert (await step(cu, "click", index=2, expect="x")).text.startswith(STALE_MARK_TEXT.format(index=2))
    assert rig.desk.inputs == ()


async def test_a_control_only_scrolled_out_of_view_is_never_re_aimed_at_a_twin(rig, monkeypatch):
    # review, 2026-12-01: a list that scrolls by itself must not move the click onto another row's same button
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch)

    async def still_there(node_id: int) -> bool:
        return True

    monkeypatch.setattr(rig.page, "has_node", still_there)
    assert (await step(cu, "click", index=2, expect="x")).text.startswith(STALE_MARK_TEXT.format(index=2))
    assert rig.desk.inputs == ()


async def test_a_twin_far_from_where_the_control_was_still_refuses(rig, monkeypatch):
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch)
    original = rig.page.targets

    async def moved():
        return tuple(replace(t, box=replace(t.box, y=t.box.y + 300)) if t.text == "Jobs" else t
                     for t in await original())

    monkeypatch.setattr(rig.page, "targets", moved)
    assert (await step(cu, "click", index=2, expect="x")).text.startswith(STALE_MARK_TEXT.format(index=2))


async def test_a_stale_number_comes_back_with_a_fresh_glance_so_the_next_act_needs_no_look(rig, monkeypatch):
    # owner, 2026-12-01 ("smooth like Grok"): the refusal itself carries the page as it is now, numbered again,
    # so the bot's next step can act on a current view instead of spending a turn on look
    cu = rig.computer()
    await step(cu, "look")
    _redraw(rig, monkeypatch, twins=2)
    refused = await step(cu, "click", index=2, expect="x")
    assert refused.text.startswith(STALE_MARK_TEXT.format(index=2)) and refused.looked
    assert "Jobs" in refused.text and rig.desk.inputs == ()
    again = await step(cu, "click", index=1, expect="the note box is focused")
    assert "Look first" not in again.text and [verb for verb, _, _ in rig.desk.inputs][-1] == "click"
