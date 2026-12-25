"""A sign-in form's own "Keep me signed in" box (owner, 2026-12-03: "if Gela sees keep me signed in somewhere, ask me,
or show a checkbox in the card when I add the ID and password").

``set_keep_box`` finds the page's one checkbox whose words say keep me signed in, stay signed in or remember me (in
English or Spanish; never one inside another site's frame), reads whether it is ticked, and clicks it only when that
differs from your answer, then reads it back. Two such boxes, or none, are left alone. Your answer comes from the
password card's checkbox, or from Vault: passwords when Roost fills a saved login (Always: kept signed in). A click
here never sends the form: the bot still clicks Sign in itself."""

from __future__ import annotations

import logging
import re
from typing import Any, Final, Literal

from roost.computer_use.models import PageTarget
from roost.desk import ScreenInput
from roost.desk.page_geometry import viewport_to_screen

logger = logging.getLogger(__name__)

KeepBox = Literal["ticked", "unticked", "as_is", "none"]
TICKED: Final = "ticked"
UNTICKED: Final = "unticked"
AS_IS: Final = "as_is"            # the box already said what you asked
NONE: Final = "none"              # no such box, two of them, or it didn't take the click

_KEEP_WORDS: Final = re.compile(
    r"keep me (signed|logged) ?in|stay (signed|logged) ?in|remember me|keep me logged|"
    r"mantener(me)? (la )?sesi[oó]n|recu[eé]rdame|recordarme|no cerrar sesi[oó]n",
    re.IGNORECASE)


def keep_box(target: PageTarget) -> bool:
    """A checkbox of the top page whose own words ask to keep you signed in."""
    if target.kind != "checkbox" or target.cross_origin_frame or target.card_field:
        return False
    return bool(_KEEP_WORDS.search(f"{target.text} {target.visible_text}"))


async def set_keep_box(page: Any, desk: Any, keep: bool) -> KeepBox:
    """Tick (``keep``) or untick the page's one keep-me-signed-in box. Never raises for a page that won't play:
    ``NONE`` then, and the sign-in carries on as before."""
    boxes = [target for target in await page.targets() if keep_box(target)]
    if len(boxes) != 1:
        return NONE
    box = boxes[0]
    if await page.box_checked(box.node_id) is keep:
        return AS_IS
    geo = await page.geometry()
    x, y = viewport_to_screen(box.box.center(), geo)
    await desk.send_input(ScreenInput("move", x, y, window=geo.window_rect))
    await desk.send_input(ScreenInput("click", x, y, window=geo.window_rect))
    if await page.box_checked(box.node_id) is not keep:
        logger.info("a keep-me-signed-in box did not take the click")
        return NONE
    return TICKED if keep else UNTICKED
