"""Facts to the one escaped text a check sends: every text is data, capped, and escaped with quotes."""

from __future__ import annotations

import html

from roost.reviewer.models import Consent, ReviewFacts


def _esc(text: str, limit: int) -> str:
    return html.escape(text[:limit], quote=True)


def _esc_tail(text: str, limit: int) -> str:
    return html.escape(text[-limit:], quote=True)


def _consent(consent: Consent) -> str:
    cap = _esc_tail if consent.keep == "tail" else _esc
    if consent.nested or len(consent.parts) != 1:
        tag = consent.part_tag
        lines = "\n".join(f"<{tag}>{cap(part, consent.limit)}</{tag}>" for part in consent.parts)
        return f"<{consent.tag}>\n{lines}\n</{consent.tag}>"
    return f"<{consent.tag}>{cap(consent.parts[0], consent.limit)}</{consent.tag}>"


def render(facts: ReviewFacts) -> str:
    lines = [_consent(facts.consent)]
    lines.extend(f"<{f.tag}>{_esc(f.text, f.limit)}</{f.tag}>" for f in facts.fields)
    lines.extend(facts.extra)
    return "\n".join(lines)
