# Research B: faster, cheaper page reading (`fetch_text`)

**Owner decision, 2026-11-11.** Reading a page meant `open_page`/`read_page`: the bot's one tab navigates (up to
20 s), and the accessibility-tree text comes back cut at `PAGE_TEXT_LIMIT` (12 000) with its menus and footers.
Helpers share that one tab through `LockedDesk`, so they take turns. After `COMPACT_AFTER_STEPS` results an old page
fold to a bare stub (`roost/talk/compact.py`), so a long run forgot which pages it had read. This track adds one
read tool, lets helpers use it side by side, and keeps the evidence when a page folds.

## 1. `fetch_text(url, start?, find?)` (`roost/fetch_text/`)

- **The fetch, not a navigation.** `Desk.fetch_resource(url, max_bytes)` is new on the desk protocol:
  `DeskBrowserPage.fetch_resource` checks the address (`check_url`, as `open_page` does) and uses the browser's own
  network through CDP's `Network.loadNetworkResource` + `IO.read` (`roost/desk/page_fetch.py`, the path `read_pdf`
  already used): the bot's cookies, its egress, into memory, no page script, and the tab stays where it is. The
  same path serves a Linux computer and Mac Brave (both are the desk's CDP page), so there is no Mac refusal.
  `FakeDesk.serve_file(url, bytes)` scripts it for tests; `fetch_calls` records the checked addresses.
- **Caps as constants.** `FETCH_TEXT_MAX_BYTES` (5 MB, `FileTooBig` past it), `FETCH_TEXT_TIMEOUT_S` (20 s for the
  fetch, and again for the extraction), `FETCH_TEXT_MAX_CHARS` (the text kept for paging), `FETCH_TEXT_MIN_CHARS`
  (less is a script-only page), `FETCH_TEXT_TITLE_MAX`, `FETCH_TEXT_URL_MAX`, `FETCH_TEXT_LINKS_MAX`.
- **The extraction** (`extract.py`, in a thread). `sniff` tells a PDF (`is_pdf`), HTML (a doctype or `<html>`,
  `<head>`, `<body>` within `FETCH_TEXT_SNIFF_BYTES`) and anything else apart. **jusText** (BSD-2-Clause; `lxml`
  BSD-3-Clause, `lxml_html_clean` BSD-3-Clause) classifies each paragraph as content or boilerplate, with the
  English and Spanish stop lists together; scripts, styles and comments are gone first. A page whose every
  paragraph looks like boilerplate (an opening-hours page) falls back to all its paragraphs. The title comes from
  `<title>`; the page's absolute web links (at most `FETCH_TEXT_LINKS_MAX`) are kept for the run's link scope.
  *trafilatura was ruled out by the licence allowlist:* its `courlan` needs `tld` (MPL-1.1 / GPL-2.0 / LGPL-2.1)
  and its `htmldate` needs `regex` (Apache-2.0 AND CNRI-Python). jusText is trafilatura's own fallback extractor.
- **The reply** (`read.py`) mirrors `read_text`: one escaped `<untrusted_page url="…" title="…">` whose first line
  says `Page text of "Title": characters a–b of n.`, a window of `CU_READ_TEXT_CHARS` cut at a line end, and
  `More: fetch_text url=… start=b` when there is more; `find` shows only the lines holding the words (case and
  accents aside, `CU_READ_FIND_HITS_MAX`, `CU_READ_FIND_CONTEXT`). Card numbers are hidden as everywhere.
- **What it says instead** (`texts.py`, fixed sentences, never a word of the page): a `.pdf` address or PDF bytes
  point to `read_pdf`; non-HTML says there is no page text; a page with less than `FETCH_TEXT_MIN_CHARS` of main
  text says the site needs its scripts and to use `open_page`; a failed, too big or slow fetch, a blocked address,
  a busy or unavailable computer each have their line. None of these taints the run.
- **The gate, exactly as `open_page`.** `roost/talk/new_site.py:PAGE_OPENERS = {open_page, fetch_text}`:
  `judge` applies the site-fresh / owner-chat open (`fresh_open`, with the canonical address), D4's link guard
  (`allowed` with the stored entry, `new_site` Open card where one can be shown, else `LINK_REFUSAL_TEXT`) to both.
  An Open card's Yes opens the address in the tab (`page_step`), and the run that carries on may fetch it. The
  runner's `_fetch_text` waits while you hold the computer (`_hands_refusal`), taints the run when text reached the
  model and merges the page's address, the links in its text and its own links into the link scope; `last_url`
  and `last_host` (the tab's page) are untouched.
- **Where it is offered.** A `read` in the catalog, in `EVERY_BOT_TOOLS`, `DESK_TOOLS` and the core tool group
  (`CORE_TOOLS`), so it is offered with `web_search`; the plain step is `Read <host>` (`roost/talk/plain_steps.py`,
  never the path or query). One line in every bot's instructions (`_READING_TEXT`): prefer `fetch_text` to read,
  `open_page` to click, sign in or when the page needs scripts, `read_pdf` for a PDF.

## 2. Helpers (`roost/helpers/`)

A helper gets `fetch_text` as any other read (`helper_tool_names` minus `HELPER_DENIED`). `LockedDesk` locks only
the calls that move the tab (`open_page`, `read_page`, `search_page`); `fetch_resource` passes through, so three
helpers' fetches run side by side while one of them may hold the tab. The helper prompt now asks each report to end
with the links it used, one per line, so the parent can cite or fetch them.

## 3. Compaction keeps the evidence (`roost/talk/compact.py`)

A folded result of a page tool (`PAGE_TOOLS`: `open_page`, `read_page`, `read_text`, `fetch_text`, `read_pdf`,
`web_search`) becomes `[page no longer shown: "Title" https://… ; read it again if you need it]`, the title and
address read from the result's `<untrusted_page>` header (still escaped, clipped to `COMPACT_STUB_TITLE_MAX` and
`COMPACT_STUB_URL_MAX`). `wrap_page` now puts a page's title in that header when it has one, so `open_page` and
`read_page` results carry it too. Every other result folds to the bare stub as before; the batches, the kept newest
results and the never-folded errors are unchanged.

## 4. Tests (`tests/test_fetch_text.py`)

The tool's place (catalog, core group, helpers), the arguments, the plain step, sniffing and extraction on a fixture
article (menus, scripts and footers gone, the title and links kept), paging and `find`, the tiny / non-HTML / PDF
answers, every failure line, `DeskBrowserPage.fetch_resource` by fixed CDP with no `Page.navigate`,
`KeeperDesk.fetch_resource` on both computers, a helper's fetch under a held tab lock, the page stubs, and in a run:
the taint, no tab moved, and a guarded run's refusal identical to `open_page`'s. Nothing touches the network.
