"""An act aimed by a look's number (fast pages, slice 2): the number becomes a live control, or a refusal.

The number names a backend node from the newest look (``PageMarks``). It is read again on the live page
(``target_for``: still there and in view) and must still be the same control (``same_mark``) on the same page
address. Only then does the runner build the resolution the gate judges, from that live control. A card's
approved re-run names the stored control instead (``pinned``), and ``same_target`` checks the rest.

Owner, 2026-12-01: a page that redrew itself gives its controls new nodes. When the numbered node is gone, the one
live control on the same address that matches it in everything but its node (``twin``) is the control; none or
several still refuse."""

from __future__ import annotations

from dataclasses import replace

from roost.computer_use.marks import PageMarks, same_mark, same_page
from roost.computer_use.models import PageTarget, without_counts
from roost.computer_use.texts import NO_MARK_TEXT, STALE_MARK_TEXT
from roost.constants import CU_TWIN_SHIFT_MAX_PX


async def indexed(page, marks: PageMarks, index: int, url: str) -> tuple[PageTarget | None, str]:
    """The live control for ``index``, or None and the sentence why not."""
    stored = marks.control(index)
    if stored is None:
        return None, NO_MARK_TEXT.format(index=index)
    if not same_page(marks.url, url):
        return None, STALE_MARK_TEXT.format(index=index)
    live = await pinned(page, stored) or await twin(page, stored)
    if live is None:
        return None, STALE_MARK_TEXT.format(index=index)
    return live, ""


async def twin(page, stored: PageTarget) -> PageTarget | None:
    """The redrawn control: the only live one that is ``stored`` in every way but its node and sits where it was,
    when the stored node is gone from the page. A node only scrolled out of view is never replaced (review,
    2026-12-01: a list that scrolls by itself would move the click onto another row's same button)."""
    if await page.has_node(stored.node_id):
        return None
    matches = [live for live in await page.targets()
               if live.node_id != stored.node_id and _near(stored, live)
               and same_mark(stored, replace(live, node_id=stored.node_id))]
    return matches[0] if len(matches) == 1 else None


def _near(stored: PageTarget, live: PageTarget) -> bool:
    (sx, sy), (lx, ly) = stored.box.center(), live.box.center()
    return abs(sx - lx) <= CU_TWIN_SHIFT_MAX_PX and abs(sy - ly) <= CU_TWIN_SHIFT_MAX_PX


def _counts_aside(target: PageTarget) -> PageTarget:
    return replace(target, text=without_counts(target.text), visible_text=without_counts(target.visible_text),
                   form_submit_text=without_counts(target.form_submit_text))


async def pinned(page, stored: PageTarget | None, *, counts_free: bool = False) -> PageTarget | None:
    """The stored control read again from the live page, when it is still the same control and in view.
    ``counts_free`` (a card's send, submit or accept, owner 2026-11-03): a count in its label may have changed."""
    if stored is None:
        return None
    live = await page.target_for(stored.node_id)
    if live is None:
        return None
    if same_mark(stored, live):
        return live
    return live if counts_free and same_mark(_counts_aside(stored), _counts_aside(live)) else None
