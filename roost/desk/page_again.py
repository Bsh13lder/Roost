"""What a late Yes needs to know of a page (owner, 2026-12-24, ``roost/computer_use/find_again.py``).

``around``: a fingerprint of the words around a control, so a "Follow" beside one person is never taken for the
"Follow" beside another. It climbs from the control until at least ``AROUND_MIN_CHARS`` of other text are in reach.

``read_use``: whether anyone has used this very document. The browser itself says so (``navigator.userActivation``:
any click, tap or key since it loaded, whoever made it), read in an isolated world the page can't redefine. Chromium
carries that over a same-site link, so the document's load time and the browser's clock come along: a page that loaded
after the run's last input is unused all the same. Text in any box or a chosen file counts as used. Anything
unreadable is ``USED``."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from roost.desk.cdp import CdpReplyError
from roost.desk.page_dom import DomIndex
from roost.desk.page_geometry import CdpSender
from roost.desk.ready import isolated_value

AROUND_MIN_CHARS = 200
_USE_EXPRESSION = (
    "(() => { const skip = ['hidden','submit','button','reset','image','checkbox','radio','range','color'];"
    " const full = e => e.type === 'file' ? e.files.length > 0 : !skip.includes(e.type) && e.value !== '';"
    " const filled = [...document.querySelectorAll('input,textarea')].some(full)"
    " || [...document.querySelectorAll('[contenteditable=\"\"],[contenteditable=\"true\"]')]"
    ".some(e => e.textContent.trim() !== '');"
    " return [navigator.userActivation.hasBeenActive, filled, performance.timeOrigin,"
    " performance.timeOrigin + performance.now()]; })()"
)


@dataclass(frozen=True)
class PageUse:
    active: bool          # a click, tap or key reached it (or the page before it on the same site)
    filled: bool          # a box holds text, or a file is chosen
    loaded_at: float      # the browser's clock, ms
    now: float


USED = PageUse(active=True, filled=True, loaded_at=0.0, now=math.inf)


def around(index: DomIndex, node_id: int) -> str:
    """The fingerprint of the words around the control; "" when the page has none."""
    own = len(_words(index.text_under(node_id)))
    text = ""
    for node in index.ancestors(node_id):
        text = _words(index.text_under(node.backend_id))
        if len(text) - own >= AROUND_MIN_CHARS:
            break
    return hashlib.sha256(text.encode()).hexdigest() if len(text) > own else ""


def _words(text: str) -> str:
    return " ".join(text.split())


async def read_use(client: CdpSender, session_id: str) -> PageUse:
    try:
        value = await isolated_value(client, session_id, _USE_EXPRESSION)
    except CdpReplyError:
        return USED
    if not (isinstance(value, list) and len(value) == 4 and all(isinstance(v, bool) for v in value[:2])
            and all(isinstance(v, (int, float)) for v in value[2:])):
        return USED
    return PageUse(value[0], value[1], float(value[2]), float(value[3]))
