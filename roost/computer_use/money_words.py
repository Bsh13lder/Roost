"""Money words (owner, 2026-11-27, ``docs/plans/2026-11-27-roost-money-words.md``): what a control costs.

Pure readers of a control's own words and of its dialog's text. ``money_signal`` gives a control's money kind
(``PageTarget.money``) and its amounts as the page writes them (``PageTarget.money_amount``, joined by
``MONEY_AMOUNTS_SEP``):

- ``"card"``: its form or dialog holds a card box or a payment widget's frame (filled by ``page_dom``);
- ``"currency"``: a real currency amount on its label or in its dialog's text, never a whole form's (M2: the
  reviewer on the bot's own model sees every amount and decides). Currency anywhere beats credits (round 3), so a
  page can't hide a dialog's "Total €49" behind a "5 credits" label;
- ``"credits"``: a count with a site's own credit noun on its label and no currency ("Send for 12 Connects"; M1: not
  money); every count on the label is added up for the cap;
- ``""``: none of these."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from roost.constants import (
    CREDIT_NOUNS,
    CREDITS_GAP_WORDS,
    CURRENCY_CODES,
    CURRENCY_CODES_EXACT,
    CURRENCY_SYMBOLS,
    CURRENCY_WORDS,
    MONEY_AMOUNTS_MAX,
    MONEY_AMOUNTS_SEP,
    MONEY_CONTEXT_MAX_CHARS,
)

if TYPE_CHECKING:
    from roost.computer_use.models import PageTarget

MoneyKind = Literal["card", "currency", "credits", ""]

_NUMBER = r"\d[\d.,]*\d|\d"


def _alternation(marks: tuple[str, ...]) -> str:
    return "|".join(re.escape(mark) for mark in sorted(marks, key=len, reverse=True))


_SYMBOLS = _alternation(CURRENCY_SYMBOLS)
_LETTERS = _alternation((*CURRENCY_CODES, *CURRENCY_WORDS))
_EXACT = _alternation(CURRENCY_CODES_EXACT)


def _amount_pattern(letters: str) -> str:
    """A number with a symbol before or after it, or a whole-word code or word before or after it."""
    return (rf"(?:(?:{_SYMBOLS})\s?(?:{_NUMBER}))|(?:\b(?:{letters})\s?(?:{_NUMBER}))"
            rf"|(?:(?:{_NUMBER})\s?(?:{_SYMBOLS}|\b(?:{letters})\b))")


_CURRENCY = re.compile(_amount_pattern(_LETTERS), re.IGNORECASE)
_CURRENCY_EXACT = re.compile(_amount_pattern(_EXACT))
# a count, at most CREDITS_GAP_WORDS words, then a credit noun ("12 Connects", "50 boost Connects")
_CREDITS = re.compile(rf"({_NUMBER})\s*(?:[^\W\d_]+\s+){{0,{CREDITS_GAP_WORDS}}}?"
                      rf"({_alternation(CREDIT_NOUNS)}|cr[ée]ditos?)\b", re.IGNORECASE)
COSTS_TEXT = "Costs {amount}"
AMOUNT_TEXT = "Amount on the page: {amount}"


def find_amounts(text: str) -> tuple[str, ...]:
    """Every real currency amount as the page writes it ("$400", "36,50 €", "400 dollars"), in page order."""
    found = sorted([*_CURRENCY.finditer(text), *_CURRENCY_EXACT.finditer(text)], key=lambda m: m.start())
    return tuple(dict.fromkeys(match.group(0).strip() for match in found))


def find_currency(text: str) -> str:
    """The first real currency amount as the page writes it, or ""."""
    amounts = find_amounts(text)
    return amounts[0] if amounts else ""


def _count(number: str) -> int:
    digits = re.sub(r"[.,]\d{1,2}$", "", number)          # "12.00" is twelve; "1,000" is a thousand
    return int(re.sub(r"\D", "", digits) or 0)


def find_credits(text: str) -> tuple[int, str] | None:
    """Every count with a site's own credit noun added up, with the first noun as the page writes it
    ((62, "Connects") for "Send for 12 Connects + 50 boost Connects"), or None."""
    found = list(_CREDITS.finditer(text))
    if not found:
        return None
    return sum(_count(match.group(1)) for match in found), found[0].group(2)


def amount_value(amount: str) -> float:
    """An amount's number ("1.234,56 €" and "$1,234.56" are both 1234.56); 0 when it holds none."""
    found = re.search(_NUMBER, amount)
    digits = found.group(0) if found else "0"
    marks = [i for i, char in enumerate(digits) if char in ".,"]
    if not marks:
        return float(digits)
    last = marks[-1]
    decimals = len(digits) - last - 1
    single_kind = len({digits[i] for i in marks}) == 1
    if single_kind and (len(marks) > 1 or decimals == 3):     # "1,000", "1.000.000": thousands only
        return float(re.sub(r"\D", "", digits))
    whole = re.sub(r"\D", "", digits[:last]) or "0"
    return float(f"{whole}.{digits[last + 1:]}")


def _kept(own: tuple[str, ...], near: tuple[str, ...]) -> tuple[str, ...]:
    """At most MONEY_AMOUNTS_MAX amounts that never lose the total (review round 4): its own first, then the
    dialog's largest by value, first and last, then the dialog's last others, in page order."""
    rest = tuple(amount for amount in near if amount not in own)
    room = max(MONEY_AMOUNTS_MAX - len(own), 0)
    if len(rest) <= room:
        return (*own[:MONEY_AMOUNTS_MAX], *rest)
    must = {max(range(len(rest)), key=lambda i: amount_value(rest[i])), 0, len(rest) - 1}
    chosen = set(sorted(must)[:room])
    for index in reversed(range(len(rest))):
        if len(chosen) >= room:
            break
        chosen.add(index)
    return (*own[:MONEY_AMOUNTS_MAX], *(rest[i] for i in sorted(chosen)))


def money_signal(label: str, context: str, *, card: bool) -> tuple[MoneyKind, str]:
    """A control's money kind and amounts: card first, then currency on its label or in ``context`` (its dialog's
    text), then credits on its label."""
    amounts = _kept(find_amounts(label), find_amounts(context[:MONEY_CONTEXT_MAX_CHARS]))
    if card or amounts:
        return ("card" if card else "currency"), MONEY_AMOUNTS_SEP.join(amounts)
    credits = find_credits(label)
    if credits is not None:
        return "credits", f"{credits[0]} {credits[1]}"
    return "", ""


def amounts_of(target: PageTarget) -> frozenset[str]:
    """The amounts a control was read with, as a set (``same_target`` compares every one)."""
    return frozenset(part for part in target.money_amount.split(MONEY_AMOUNTS_SEP) if part)


def credits_count(target: PageTarget) -> int | None:
    """How many of a site's own credits the control spends, or None when it names none."""
    if target.money != "credits":
        return None
    found = find_credits(target.money_amount)
    return found[0] if found is not None else None


def money_fact(target: PageTarget | None) -> str:
    """The cost in plain words for a card row and the reviewers ("Costs 12 Connects"), or ""."""
    if target is None or not target.money_amount:
        return ""
    if target.money == "credits":
        return COSTS_TEXT.format(amount=target.money_amount)
    return AMOUNT_TEXT.format(amount=target.money_amount)
