# Research A: better web search (an engine chain, arguments, a cache, the research prompt)

**Owner decision, 2026-11-11.** Until now `web_search` (A3, 2026-10-23) navigated the bot's own browser tab to
DuckDuckGo's plain HTML page and parsed 10 results. One engine, so its rate limits ended in stuck runs; no page 2,
no site or time filter; the search replaced the page the bot was reading; no cache, so a routine or a second bot
asked the same thing again and again. This track keeps every safety property of A3 and puts a chain of engines in
front of it.

## 1. What changed

- **An engine chain in the gateway (`roost/research/engines.py`).** `web_search` first asks
  [ddgs](https://pypi.org/project/ddgs/) (MIT), a Python metasearch library, one backend after another in the fixed
  order `WEB_SEARCH_BACKENDS` = `yahoo, brave, duckduckgo, mojeek, startpage` (live on 2026-11-11 only Yahoo answered from the owner's line). The first backend that answers with at
  least one usable result wins. Each call is ddgs's synchronous `text` run in a thread (`asyncio.to_thread`) under
  `WEB_SEARCH_ENGINE_TIMEOUT_S` (6 s); an error (a rate limit, a parse error, no network), an empty answer or a
  timeout means the next backend, and no further backend is tried once `WEB_SEARCH_ENGINES_BUDGET_S` (12 s) is
  spent. A thread whose backend outlives its timeout finishes on its own and its answer is dropped. ddgs gets only
  the engine query and fixed options (`WEB_SEARCH_REGION`, `WEB_SEARCH_SAFESEARCH`, the time limit, the page, the
  count), never anything else from the run; it runs with no proxy (`DDGS_PROXY` is not set) from the gateway
  process, not through a bot's computer.
  - **Google and Bing are disabled upstream** in ddgs 9.16 (`disabled = True` on both engine classes), so the
    installed version offers `brave, duckduckgo, grokipedia, mojeek, startpage, wikipedia, yahoo` for text. The
    owner asked for Google first; the chain starts at Yahoo until ddgs re-enables Google. `available_backends()`
    keeps the constant to the names the installed ddgs offers, in our order, so a name that disappears is skipped
    and never turned into ddgs's `auto` (which would pick engines by its own priority).
  - **Results map to the same `SearchResult`** (title, address, snippet, each cut to the A3 limits) through the
    same `result_url` check as the browser path: plain http(s) only, no credentials, port or backslash, never a
    search engine's own address. `dedupe_results` keeps the first result per address (the fragment and the host's
    case aside) and at most `WEB_SEARCH_MAX_RESULTS`.
- **The browser path is the fallback, unchanged** (`ToolRunner._browser_search`): when the chain gives nothing, the
  fixed host `WEB_SEARCH_URL` is read in the bot's own browser as before (`fallback_url` carries `site:` inside the
  query and the time as DuckDuckGo's `df`). It serves page 1 only: a `page` above 1 with no engine answer returns
  `NO_MORE_PAGES_TEXT` rather than the first page again.
- **Arguments** (`SearchArgs`, `search_args` in `roost/research/search.py`; the spec in `tool_specs.py`): `page`
  (1 to `WEB_SEARCH_PAGE_MAX` = 3; an int or a digit string), `site` (one bare host, lower case, `www.` dropped, an
  address's host accepted, a port, credentials or a single label such as `localhost` refused; `site_host`) and
  `time` (`WEB_SEARCH_TIMES`: day · week · month · year, ddgs's `d/w/m/y`). Each bad argument has its own refusal
  text (`BAD_PAGE_TEXT`, `BAD_SITE_TEXT`, `BAD_TIME_TEXT`); the query rule is A3's.
- **A cache** (`roost/research/cache.py`, `SearchCache`): in memory, per gateway process, keyed by
  (user, query folded, page, site, time), `WEB_SEARCH_CACHE_TTL_S` (10 min), at most `WEB_SEARCH_CACHE_MAX` (500)
  entries with the oldest dropped first; an empty answer is never stored, so a failed search is tried again. The
  browser path's results join it too (`WebSearcher.remember`). A cached answer is still page text: it taints the
  run and widens the link scope exactly like a fresh one.
- **`WebSearcher`** (`roost/research/searcher.py`) is cache then engines; `default_searcher()` is the gateway's one
  instance, and its engines run only on a real (keeper) desk. On a fake desk (every test, the scripted E2E) the
  engines are off, so nothing in the suite reaches the web and the A3 fixture page still answers.
- **Unchanged on purpose:** `wrap_results` (escaped, `<untrusted_page>`; it names the page past the first), the
  taint (every search taints the run), `result_scope` (each result's address and whole host join the link scope;
  nothing else the results mention), the gate kind `read`, `SEARCH_ACTIVITY` and the plain step line. An engine
  search leaves the bot's browser on the page it was reading (`last_host`, `last_url` untouched).

## 2. The research prompt (`roost/talk/chat_feel.py`)

- `RESEARCH_RULE`, in every run's chat-feel rules: run 2 or 3 different searches (other words, a site, a time
  window, page 2), open the best 2 or 3 pages, cross-check the facts that matter, stop as soon as the answer is
  solid.
- `SOURCE_RULE` gains its last sentence: when the answer drew on two or more web pages, end with a short "Sources"
  list of their links, one per line (owner, 2026-11-11). A one-source answer keeps the old rule: one short link on
  the words, never a sentence about it.

## 3. Licences

New dependency `ddgs>=9.16,<10` (MIT), pinned with a licence comment in `pyproject.toml`, `uv lock` run. Its
transitive dependencies, all on the allowlist: `primp` 2.0.1 (MIT, the HTTP client), `lxml` 6.1.3 (BSD-3-Clause),
`click` 8.5.1 (BSD-3-Clause, already in the lock through uvicorn). Checked from each wheel's metadata on
2026-11-11.

## 4. Constants (`roost/constants.py`)

`WEB_SEARCH_BACKENDS`, `WEB_SEARCH_REGION`, `WEB_SEARCH_SAFESEARCH`, `WEB_SEARCH_ENGINE_TIMEOUT_S`,
`WEB_SEARCH_ENGINES_BUDGET_S`, `WEB_SEARCH_PAGE_MAX`, `WEB_SEARCH_TIMES`, `WEB_SEARCH_SITE_MAX`,
`WEB_SEARCH_CACHE_TTL_S`, `WEB_SEARCH_CACHE_MAX`; the A3 ones (`WEB_SEARCH_URL`, `WEB_SEARCH_HOST`,
`WEB_SEARCH_ENGINE_HOSTS`, `WEB_SEARCH_MAX_RESULTS`, `WEB_SEARCH_QUERY_MAX`, `WEB_SEARCH_TITLE_MAX`,
`WEB_SEARCH_SNIPPET_MAX`, `WEB_SEARCH_HTML_MAX_CHARS`) stay.

## 5. Tests (`tests/test_web_search_engines.py`; A3's `tests/test_web_search.py` unchanged and green)

The arguments and their refusals; the engine query and the fallback address; the spec's parameters; the mapping
and the dropped links; dedupe and the cap; the chain's order, a timeout, the budget and the all-fail case (a fake
engine call, never the network); the backend constant against the installed ddgs's text engines; the cache's hit,
miss, TTL (a fake clock), cap and per-user keys; the default searcher's engines off on a fake desk; in a run: an
engine search never touches the browser, is served once from the cache, is deduped, taints and opens its hosts;
every engine failing falls back to the browser page and page 2 says so; the chain runs off the event loop; the
prompt carries `RESEARCH_RULE` and the Sources sentence.

## 6. Left for later

- Search in Spanish or another region by the account's locale (`WEB_SEARCH_REGION` is ddgs's default `us-en`;
  the query itself may be in any language).
- Google in the chain once ddgs offers it again; nothing in Roost changes but the constant.
- A cache that survives a restart, if one is ever wanted (the owner asked for in-memory).
