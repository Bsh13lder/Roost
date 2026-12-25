"""Cookie notices closed by Roost before a look (owner, 2026-12-01, after Gela and Grok both lost time to Wizz Air's
cookie notice: "it should be generically good").

``consent_answer`` picks the button inside a cookie or consent notice that declines or closes it (Reject first, then
Only necessary, then Close or Dismiss), the same buttons ``commit_class`` already calls browsing. Roost never picks
Accept for you: a notice with only Accept stays for the bot, and its card rules. ``close_consent`` clicks that button
once per site in a run, never while you hold the computer and never inside another site's frame, waits a moment and
returns Roost's own note for the look. A desk that can't take the click leaves the notice for the bot."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Final, Sequence

from roost.computer_use.commit_words import answers_consent, normalise
from roost.computer_use.models import PageTarget
from roost.constants import CU_CONSENT_SETTLE_S
from roost.desk import DeskAsleep, DeskUnavailable, InputRefusedByComputer, ScreenInput
from roost.desk.cdp import CdpClientError
from roost.desk.page_geometry import viewport_to_screen
from roost.desk.stuck import host_of_url

logger = logging.getLogger(__name__)

CLOSED_NOTE: Final = "Roost closed a cookie notice for you by clicking {label}."
# The order Roost prefers: say no to everything, then the least, then just close it.
_PREFERRED: Final = (("reject", "rechazar", "decline"), ("necessary", "essential", "necesarias"),
                     ("close", "dismiss", "no thanks", "cerrar", "no gracias"))
_NOT_CLICKED = (DeskAsleep, DeskUnavailable, InputRefusedByComputer, CdpClientError, ValueError)
# A dialog named only "privacy" may be an account's settings (review, 2026-12-01): Roost answers only a notice the page
# marks as a consent tool (``in_consent``) or a dialog that says cookies or consent.
_NOTICE_WORDS: Final = ("cookie", "consent", "consentimiento")


def _rank(target: PageTarget) -> int:
    label = normalise(target.text)
    return next((i for i, words in enumerate(_PREFERRED) if any(w in label for w in words)), len(_PREFERRED))


def _cookie_notice(target: PageTarget) -> bool:
    return target.in_consent or any(word in normalise(target.in_dialog) for word in _NOTICE_WORDS)


def consent_answer(targets: Sequence[PageTarget]) -> PageTarget | None:
    """The notice's decline or close button, the most private first; None when there is none. Never a link that
    leaves the page or a box inside another site's frame."""
    answers = [t for t in targets if not t.cross_origin_frame and not t.link_host and _cookie_notice(t)
               and answers_consent(t)]
    return min(answers, key=_rank) if answers else None


async def close_consent(page: Any, desk: Any, tried: frozenset[str], *, held: bool,
                        sleep: Callable[[float], Awaitable[None]]) -> tuple[str, frozenset[str]]:
    """``(note, tried)``: the note is empty when nothing was clicked; ``tried`` gains the site Roost tried."""
    if held or page is None:
        return "", tried
    try:
        host = host_of_url(await page.url())
        target = consent_answer(await page.targets()) if host and host not in tried else None
        if target is None:
            return "", tried
        if await page.covering(target):                # something on top would take the click instead
            return "", tried | {host}
        geo = await page.geometry()
        x, y = viewport_to_screen(target.box.center(), geo)
        await desk.send_input(ScreenInput("move", x, y, window=geo.window_rect))
        await desk.send_input(ScreenInput("click", x, y, window=geo.window_rect))
    except _NOT_CLICKED as exc:
        logger.info("cookie notice left for the bot: %s", type(exc).__name__)
        return "", tried
    await sleep(CU_CONSENT_SETTLE_S)
    return CLOSED_NOTE.format(label=target.text.strip()[:60]), tried | {host}
