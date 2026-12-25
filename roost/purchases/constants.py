"""The fixed values of buying on your word: one place, no magic numbers elsewhere."""

from __future__ import annotations

from typing import Final

SPEND_LIMIT_DEFAULT: Final = 50.0             # per purchase, compared by number with no conversion; 0 always asks
SPEND_LIMIT_MIN: Final = 0.0                  # the lowest limit: every purchase asks
SPEND_LIMIT_MAX: Final = 100000.0             # the highest limit the Settings row takes
UP_TO_MAX_TIMES: Final = 100                  # a Purchase card's Up to is at most this many times the limit
# A box whose own label holds one of these words takes a number with no source check (typing commits nothing; the
# click that sends it is judged with the amount).
AMOUNT_BOX_WORDS: Final = (
    "price", "bid", "amount", "quantity", "qty", "rate", "budget", "offer", "precio", "importe", "cantidad", "oferta",
)
NUMBER_TEXT_MAX: Final = 16                   # the longest text still read as a plain number ("1.234.567,89 EUR")
