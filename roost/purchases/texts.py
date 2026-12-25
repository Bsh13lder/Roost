"""The Purchase card's sentences, in one place."""

from __future__ import annotations

from typing import Final

UP_TO_NOT_HERE_TEXT: Final = "Up to goes only with Allow on a Purchase card."
UP_TO_NOT_A_NUMBER_TEXT: Final = "Up to must be a number above 0."
UP_TO_BELOW_AMOUNT_TEXT: Final = "Up to can't be less than the amount on the card ({amount})."
UP_TO_ABOVE_MAX_TEXT: Final = "Up to can't be more than {most:g}."

# The chat line of a purchase that ran (message kind ``purchase_line``, role system): never a silent purchase.
PURCHASE_LINE_KIND: Final = "purchase_line"
BOUGHT_ON_WORD_TEXT: Final = "Bought on {host} · {amount} · on your word"
BOUGHT_ALLOWED_TEXT: Final = "Bought on {host} · {amount} · you allowed up to {up_to}"
AMOUNT_NOT_SHOWN_TEXT: Final = "amount not shown"
# A Purchase card you allowed whose amount Roost could not read (your Allow covered that one click).
BOUGHT_UNREAD_TEXT: Final = "Bought on {host} · amount not shown · you allowed it"
