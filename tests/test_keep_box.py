"""A sign-in form's own "Keep me signed in" box (owner, 2026-12-03): the password card's checkbox and a Vault fill
tick or untick the page's one such box; anything else on the page is left alone."""

from __future__ import annotations

import pytest

from roost.desk.fake_cu import FakeComputerPage, FakeScreenState, fake_target
from roost.signin.keep_box import AS_IS, NONE, TICKED, UNTICKED, keep_box, set_keep_box

_KEEP = fake_target("checkbox", "Keep me signed in", 40, 260, width=200, tag="input", input_type="checkbox")
_TERMS = fake_target("checkbox", "I accept the terms", 40, 300, width=200, tag="input", input_type="checkbox")


class _Desk:
    def __init__(self, page: FakeComputerPage) -> None:
        self.page, self.verbs = page, []

    async def send_input(self, action) -> None:
        self.verbs.append(action.verb)
        await self.page.apply(action)


def _page(*targets) -> FakeComputerPage:
    return FakeComputerPage({"login": FakeScreenState(url="https://wizzair.com/en-gb#/login", title="Log in",
                                                      targets=targets)})


@pytest.mark.parametrize("words", ["Keep me signed in", "Stay logged in", "Remember me", "Mantener la sesión iniciada",
                                   "Recordarme"])
def test_the_words_that_mean_keep_me_signed_in(words):
    assert keep_box(fake_target("checkbox", words, 1, 1))


def test_other_checkboxes_buttons_and_other_sites_frames_are_not_it():
    assert not keep_box(_TERMS)
    assert not keep_box(fake_target("button", "Keep me signed in", 1, 1))
    assert not keep_box(fake_target("checkbox", "Remember me", 1, 1, cross_origin_frame=True))


async def test_an_unticked_box_is_ticked_and_read_back():
    page = _page(_KEEP, _TERMS)
    desk = _Desk(page)
    assert await set_keep_box(page, desk, True) == TICKED
    assert page.ticked == {_KEEP.node_id} and desk.verbs == ["move", "click"]


async def test_a_box_already_as_asked_is_not_clicked():
    page = _page(_KEEP)
    page.ticked = frozenset({_KEEP.node_id})
    desk = _Desk(page)
    assert await set_keep_box(page, desk, True) == AS_IS and desk.verbs == []


async def test_no_keeps_it_unticked():
    page = _page(_KEEP)
    page.ticked = frozenset({_KEEP.node_id})
    assert await set_keep_box(page, _Desk(page), False) == UNTICKED and page.ticked == frozenset()


async def test_none_or_two_such_boxes_are_left_alone():
    page = _page(_TERMS)
    assert await set_keep_box(page, _Desk(page), True) == NONE and page.ticked == frozenset()
    two = _page(_KEEP, fake_target("checkbox", "Remember me", 40, 340, width=200))
    desk = _Desk(two)
    assert await set_keep_box(two, desk, True) == NONE and desk.verbs == []
