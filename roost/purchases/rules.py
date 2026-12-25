"""Purchase rules (pure): what counts as a purchase, the amount Roost reads for it, and the boxes a plain number
may be typed into. Fixed rules only, never a model: the limit can't be talked around.

- A purchase is a click or key whose class is ``spend``, or a button Roost can't read (``unknown``) with a real
  currency amount on its own label (one only beside an amount, a "Save" in a dialog that shows "$25/hr", keeps the
  reviewer or its card). Card money keeps the Pay card, so it is never one; a send, submit or accept beside an
  amount (a bid, a proposal: money you quote or earn) keeps the reviewer on your words (M2).
- Its amount is the one on the control's own label when it has one, else the largest in its dialog or form; for a
  key, the label is the button Enter submits and the largest of that and what is around it counts. An amount Roost
  can't read is None, which counts as over the limit. A site's own credits are not money (M1)."""

from __future__ import annotations

import re

from roost.auto_review.rules import CARD_MONEY, class_of
from roost.computer_use.commit_words import is_text_box, normalise
from roost.computer_use.models import ActResolution, PageTarget
from roost.computer_use.money_words import amount_value, amounts_of, find_amounts
from roost.constants import CURRENCY_CODES, CURRENCY_CODES_EXACT, CURRENCY_SYMBOLS
from roost.purchases.constants import AMOUNT_BOX_WORDS, NUMBER_TEXT_MAX

CLICK_TOOL = "click"
KEY_TOOL = "press_key"                                            # Enter: its label is the button it submits
PURCHASE_TOOLS: tuple[str, ...] = (CLICK_TOOL, KEY_TOOL)          # never typing
SPEND_CLASS = "spend"
UNREAD_CLASS = "unknown"                                          # a button Roost can't read
NUMBER_FREE_FLAGS: frozenset[str] = frozenset({"contact", "secret"})   # ``text_source.text_flags``

_AMOUNT_BOX = frozenset(normalise(word) for word in AMOUNT_BOX_WORDS)
_MARKS = sorted((*CURRENCY_SYMBOLS, *CURRENCY_CODES, *CURRENCY_CODES_EXACT), key=len, reverse=True)
_MARK = re.compile("|".join(re.escape(mark) for mark in _MARKS), re.IGNORECASE)
_DIGITS_ONLY = re.compile(r"[\d.,\s]*\d[\d.,\s]*")


def _currency_amounts(target: PageTarget) -> tuple[str, ...]:
    """The amounts the control was read with that are real currency ("12 Connects" is a count, not money)."""
    return tuple(found for amount in sorted(amounts_of(target)) for found in find_amounts(amount))


def _own_amounts(target: PageTarget, tool: str) -> tuple[str, ...]:
    """The amounts on the act's own label: the control's words, or for a key the button Enter submits."""
    if tool == KEY_TOOL:
        return find_amounts(target.form_submit_text)
    return find_amounts(target.visible_text) or find_amounts(target.text)


def purchase_amount_text(target: PageTarget, tool: str = CLICK_TOOL) -> str:
    """The purchase's amount as the page wrote it ("$60"); "" for none. A click: its own label's, else the largest
    around it. A key (``tool`` ``press_key``): the target is the text box, so the label read is the button Enter
    submits, and the largest of that and what is around it counts (a box's "min €5" never hides "Buy now €500")."""
    own, near = _own_amounts(target, tool), _currency_amounts(target)
    if tool == KEY_TOOL:
        found = (*own, *near)
        return max(found, key=amount_value) if found else ""
    if own:
        return own[0]
    return max(near, key=amount_value) if near else ""


def purchase_amount(target: PageTarget, tool: str = CLICK_TOOL) -> float | None:
    """The number compared to the limit (``purchase_amount_text``'s); None for none."""
    found = purchase_amount_text(target, tool)
    return amount_value(found) if found else None


def is_purchase(r: ActResolution) -> bool:
    """True when the act spends money the spend limit judges (never card money: the Pay card keeps it). A button
    Roost can't read is one only with a currency amount on its own label: a "Save" beside "$25/hr" is not."""
    target = r.target
    if target is None or r.tool not in PURCHASE_TOOLS:
        return False
    if target.money == CARD_MONEY or target.form_has_card:
        return False
    found = class_of(r)
    return found == SPEND_CLASS or (found == UNREAD_CLASS and bool(_own_amounts(target, r.tool)))


def is_amount_box(target: PageTarget) -> bool:
    """A plain text box whose own label names a price, bid, amount or quantity (never a secret or card box)."""
    if not is_text_box(target) or target.secret_field or target.card_field or target.read_only:
        return False
    words = {*normalise(target.text).split(), *normalise(target.visible_text).split()}
    return not words.isdisjoint(_AMOUNT_BOX)


def is_number_text(text: str) -> bool:
    """A plain number as people type one: digits, dots, commas and spaces with at most one currency symbol or
    code ("550", "$25", "1.234,56 €"), at most ``NUMBER_TEXT_MAX`` characters."""
    if len(text) > NUMBER_TEXT_MAX:
        return False
    return _DIGITS_ONLY.fullmatch(_MARK.sub(" ", text, count=1)) is not None


def _numbers_only(text: str) -> bool:
    """Earlier typing that was nothing but numbers (any length: several tries joined), or nothing at all."""
    return not text or _DIGITS_ONLY.fullmatch(_MARK.sub(" ", text)) is not None


def amount_flags(target: PageTarget | None, text: str, flags: frozenset[str], prior: str = "") -> frozenset[str]:
    """The typing flags without ``contact`` and ``secret`` when ``text`` is a plain number for an amount box (a bid
    of 612345678 is not a phone number); any other box or text keeps ``flags`` as they are. ``prior``: what the run
    typed into that box before, when ``flags`` judge the two joined: words there keep the flags too."""
    if target is None or not flags or not is_amount_box(target):
        return flags
    return flags - NUMBER_FREE_FLAGS if is_number_text(text) and _numbers_only(prior) else flags
