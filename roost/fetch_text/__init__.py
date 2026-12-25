"""fetch_text (owner, 2026-11-11, research B; docs/plans/2026-11-11-roost-research-reading.md).

A page's main text, fetched through the bot's own browser network (its cookies, its egress) without moving its
tab, extracted without menus and footers (``extract.py``, jusText), paged by ``start`` and searched by ``find`` like
``read_text`` (``read.py``). The gate judges it exactly as ``open_page`` (``roost/talk/new_site.py:PAGE_OPENERS``),
and its text taints the run like any page."""
