"""How a page's text reaches the model: escaped, wrapped in ``<untrusted_page>``, card numbers hidden. Split out of
``roost/talk/tool_runner.py``, which re-exports every name here."""

from __future__ import annotations

import html

from roost.desk import PageText
from roost.desk.card_redact import hide_card_numbers
from roost.desk.stuck import host_of_url


def escape_tags(text: str) -> str:
    """Neutralize ``&``/``<``/``>``/quotes so ``text`` can never smuggle a
    fake closing tag (or a fake attribute) into whatever structural
    wrapper it's about to be embedded in.

    Fix round 1, finding 3: ``&`` MUST be escaped first (``html.escape``
    does this). A page whose raw text already contains the literal,
    pre-entity-encoded string ``"&lt;/untrusted_page&gt;"`` has no real
    ``<``/``>`` characters in it at all -- escaping ``<``/``>`` alone
    would leave that string byte-for-byte identical to how THIS function
    escapes a real ``</untrusted_page>``, letting the page's own text
    impersonate our wrapper's closing tag. Escaping ``&`` first turns the
    attacker's literal ampersand into ``&amp;`` (``"&amp;lt;...&amp;gt;"``),
    which no longer collides with anything this function itself produces.
    """
    return html.escape(text, quote=True)


host_of = host_of_url


def wrap_page(page: PageText) -> str:
    """The page as the model reads it. Its title rides in the header (escaped) when it has one, so a folded result's
    stub can still name the page (``roost/talk/compact.py``)."""
    title = f' title="{escape_tags(page.title)}"' if page.title else ""
    return (f'<untrusted_page url="{escape_tags(page.url)}"{title}>'
            f'{escape_tags(hide_card_numbers(page.text))}</untrusted_page>')


def page_result_text(page: PageText, text: str) -> str:
    """§4: a read that came after the bot's tab crashed and was opened again starts with the fixed notice (never a
    word of the page); an ordinary read is ``text`` alone."""
    return f"{page.notice} {text}" if page.notice else text
