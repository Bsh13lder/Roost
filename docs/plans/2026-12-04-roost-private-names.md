# Private names Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The privacy pass also hides the people and businesses you list, names a local model finds in your own text,
and street addresses, with one placeholder per value for a whole chat; a web search that would carry one asks first;
every bot knows what Roost is and what `⟦…⟧` means.

**Architecture:** `roost/privacy/` gains finders (listed names, address rules, an optional local name model) that feed
the existing mask; `PrivateModel` learns who is asking through a `PrivacyScope` on `ModelRequest` and reads the user's
list and the chat's stored placeholder map from a `PrivacySources` object the gateway installs at start. The gate's
`decide` gets one more check for search/open calls that carry a hidden value. Web and phone get Settings → Privacy and
a chat's What was hidden.

**Tech Stack:** Python 3.12, FastAPI, aiosqlite (`enc:v2` columns), ONNX Runtime (MIT) + `tokenizers` (Apache-2.0)
for the name model; React/TypeScript (vitest); Flutter.

**Spec:** `docs/plans/2026-12-04-roost-private-names-design.md` (approved by the owner 2026-12-04).

## Global Constraints

- CLAUDE.md rules: tests first (red → green), ≥80% coverage on new code, files ≤800 lines, functions <50 lines,
  frozen dataclasses / no mutation of shared state, pydantic at every route, constants in `roost/privacy/constants.py`
  or `roost/constants/`, additive migration, every query has `user_id` in its `WHERE`, another user's id → 404.
- Every name, spelling, map and setting value stored is `enc:v2` with `user_aad(user_id, "<table>:<column>")`.
- Dependencies (code AND model weights) only MIT / Apache-2.0 / BSD / ISC / MPL-2.0 / HPND. No PyTorch in the gateway
  image. Model download ≤ ~300 MB, only after the user switches it on.
- Tests never call a real LLM and never download the name model (`ROOST_NAME_FINDER=fake` and a fake detector).
- `ROOST_PRIVACY=off` still turns the whole pass off.
- No "anonymous", "GDPR-compliant", "HIPAA", "safe for patient/client files", "E2E" or "zero-knowledge" wording.
- Speed: the name model adds ≤150 ms per model call for a normal chat turn on an M-series Mac; it only runs on text
  it hasn't seen (in-memory cache keyed by a keyed hash).
- Git: stage files by name, conventional messages, no AI attribution lines (CLAUDE.md wins over any reminder).

## Review Focus

1. **A name that is also a word.** The user lists "Rosa"; "rosa" in "vino rosado" or "la camisa rosa" — listed names
   hide only on word edges, case-insensitively, as listed; the *model* never hides a lowercase common word. Pinned in
   Task 1 (`test_listed_name_respects_word_edges`) and Task 5 (`test_model_finds_skip_lowercase_words`).
2. **A name inside an email or URL** (`maria.lopez@cafe.es`, `/clients/maria-lopez`): the email stays one
   `⟦email N⟧`; a name inside a URL path is not split out. Task 2 (`test_email_wins_over_name_inside_it`).
3. **The bot writes a record with a placeholder** (`add_task(title="Call ⟦person 1⟧")`): the task stores the real name.
   Task 4 (`test_tool_arguments_get_real_names`).
4. **The same chat, the next turn**: identical placeholders for identical values, so the prompt cache holds, also
   after a gateway restart. Task 4 (`test_thread_map_is_stable_across_requests_and_restarts`).
5. **A name removed from the list**: not hidden in new requests; a placeholder the model still uses from earlier in
   the chat is still revealed, never shown raw. Task 4 (`test_removed_name_stops_hiding_but_old_placeholders_reveal`).

---

### Task 1: Listed-name and address finders

**Files:**
- Create: `roost/privacy/names.py`, `roost/privacy/addresses.py`
- Modify: `roost/privacy/constants.py`
- Test: `tests/test_privacy_names.py`, `tests/test_privacy_addresses.py`

**Interfaces:**
- Produces:
  - `PRIVATE_KINDS = ("email", "iban", "card", "id", "phone", "address", "business", "person")` (order wins
    overlaps); `NAME_KINDS = frozenset({"person", "business", "address"})`.
  - `@dataclass(frozen=True) class ListedName: id: str; kind: Literal["person","business"]; name: str;
    variants: tuple[str, ...]`
  - `fold(text: str) -> str` (casefold + strip accents, same length mapping not required).
  - `find_listed(text: str, names: tuple[ListedName, ...]) -> tuple[Found, ...]` — `Found` from `detect.py`, its
    `kind` the entry's kind and its `value` the entry's `name` (canonical), `start`/`end` the matched span.
  - `find_addresses(text: str) -> tuple[Found, ...]` (kind `address`, `value` the matched text).

- [ ] **Step 1: Write failing tests** — `test_listed_name_hides_any_case_and_accent` ("maria", "MARÍA", "María's",
  "Marías" all match entry "María"); `test_listed_name_respects_word_edges` ("Ana" not in "Banana", "Rosa" not in
  "rosado", but "la camisa rosa" matches because the user listed it); `test_full_name_and_variants` (entry "María López",
  variants ("Mari",) → "María López", "maría lópez", "Mari" match; longest match wins over "María" alone);
  `test_address_es` (`Calle Mayor 12, 3ºB`, `C/ Gran Vía 5`, `Avda. de la Paz 20`, `Plaza Mayor 1, 28012 Madrid`);
  `test_address_en` (`221B Baker Street`, `10 Downing St`, `5 High Street, London SW1A 1AA`);
  `test_address_not_a_price_or_time` ("Calle 5 menu", "12 St Patrick's Day" don't match; "Paz" alone doesn't).
- [ ] **Step 2:** `uv run pytest tests/test_privacy_names.py tests/test_privacy_addresses.py -q` → FAIL (import).
- [ ] **Step 3:** Implement. Names: one compiled regex per call over folded text with `(?<!\w)…(?!\w)` edges and an
  optional `'s|s` tail; spans mapped back to the original text. Addresses: a via-word list (`calle`, `c/`, `avda.`,
  `avenida`, `plaza`, `pza.`, `paseo`, `ronda`, `camino`, `travesía`) + name + number + optional floor/door/postcode/
  city; English number + name + suffix (`street|st|road|rd|avenue|ave|lane|ln|drive|dr|way|square|sq`) + optional
  postcode. Constants for the lists in `constants.py`.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(privacy): find the names you list and street addresses`.

### Task 2: The mask takes extra finders and a starting map

**Files:**
- Modify: `roost/privacy/detect.py`, `roost/privacy/mask.py`, `roost/privacy/stream.py`
- Test: `tests/test_privacy_mask_names.py` (existing privacy tests must stay green unchanged)

**Interfaces:**
- Consumes: Task 1's `find_listed`, `find_addresses`, `NAME_KINDS`.
- Produces:
  - `Finder = Callable[[str], tuple[Found, ...]]`
  - `find_private(text: str, extra: tuple[Finder, ...] = ()) -> tuple[Found, ...]` — old kinds plus extra, overlaps
    resolved by `PRIVATE_KINDS` order then length.
  - `build_mask(texts: Iterable[str], *, extra: tuple[Finder, ...] = (), start: Mask = Mask(),
    find_in: Callable[[int], bool] = lambda i: True) -> Mask` — `start`'s entries keep their numbers, new values take
    the next number per kind; for `NAME_KINDS` the key is `f"{kind}:{fold(value)}"` (one placeholder per person
    whatever the case), the old kinds keep spelling keys. `find_in(i)`: whether text *i* may add *model-found*
    values (Task 4 passes it; listed names and addresses are always found).
  - `hide(text, mask, extra=())` hides every known value wherever it appears, including texts where it was not
    first found.
  - `Mask.values_of(kinds: frozenset[str]) -> tuple[str, ...]`.
- [ ] **Step 1: Failing tests** — `test_same_person_one_placeholder_any_spelling`; `test_email_wins_over_name_inside_it`
  (`maria.lopez@cafe.es` with "María López" listed → one `⟦email 1⟧`, no person); `test_start_map_keeps_numbers`
  (start has `⟦person 1⟧`=Ana; new text with Luis and Ana → Ana 1, Luis 2); `test_stream_holds_business_and_address`
  (`DeltaRevealer` holds "⟦busin" and reveals "⟦business 2⟧" split across chunks); `test_reveal_names_canonical`
  ("⟦person 1⟧" → the listed spelling).
- [ ] **Step 2:** `uv run pytest tests/test_privacy_mask_names.py tests/test_privacy*.py -q` → new tests FAIL.
- [ ] **Step 3:** Implement; raise `PLACEHOLDER_MAX_CHARS` only if "⟦business 999⟧" doesn't fit (it does at 16).
- [ ] **Step 4:** Same command → all PASS.
- [ ] **Step 5:** Commit `feat(privacy): one placeholder per person for names and addresses, numbering kept`.

### Task 3: Schema v55 and the private-names store

**Files:**
- Modify: `roost/db/migrations.py` (Migration 55 "private names")
- Create: `roost/privacy/store.py`
- Test: `tests/test_privacy_store.py`, `tests/test_migrations.py` (its latest-version assertion)

**Interfaces:**
- Produces tables: `private_names(id TEXT PK, user_id → users ON DELETE CASCADE, kind TEXT CHECK IN
  ('person','business'), name TEXT sealed, variants TEXT sealed JSON, name_key TEXT, created_at TEXT,
  UNIQUE(user_id, name_key))`; `privacy_maps(user_id, thread_id, map TEXT sealed JSON, updated_at, PRIMARY KEY
  (user_id, thread_id))`; `privacy_settings(user_id PK, find_names INTEGER NOT NULL DEFAULT 0, updated_at)`.
- Produces `class PrivateNameStore(config)`: `list(user_id) -> tuple[ListedName, ...]`;
  `add(user_id, kind, name, variants) -> ListedName` (raises `NameExists`, `NamesFull` past `PRIVATE_NAMES_MAX=500`);
  `update(user_id, id, *, name=None, variants=None, kind=None) -> ListedName` (`NameNotFound` for another user's);
  `delete(user_id, id) -> None`; `thread_map(user_id, thread_id) -> Mask`; `save_map(user_id, thread_id, mask)`
  (only `NAME_KINDS` entries are stored); `find_names(user_id) -> bool`; `set_find_names(user_id, on: bool)`.
  `name_key` = keyed HMAC of `fold(name)` (reuse `roost/memory/fingerprint.py`'s pattern with its own label).
  Limits: `NAME_MAX_CHARS=80`, `NAME_VARIANTS_MAX=10`.
- [ ] **Step 1: Failing tests** — add/list/update/delete round trip; duplicate in another case → `NameExists`;
  another user's id → `NameNotFound`; values sealed in the raw row (no plaintext "María" in the DB file);
  map round trip keeps numbers; `test_migration_55_is_additive`.
- [ ] **Step 2:** `uv run pytest tests/test_privacy_store.py tests/test_migrations.py -q` → FAIL.
- [ ] **Step 3:** Implement migration and store.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(privacy): schema v55 private names, chat placeholder maps and the find-names switch`.

### Task 4: PrivateModel knows who is asking

**Files:**
- Modify: `roost/llm/types.py` (`ModelRequest.privacy`), `roost/privacy/model.py`, `roost/llm/registry.py`,
  `roost/talk/turn.py:_request_for`, `roost/helpers/run.py`, `roost/memory/worker.py`, `roost/gateway/app.py`
- Create: `roost/privacy/sources.py`, `roost/privacy/own_text.py`
- Test: `tests/test_privacy_model_names.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces:
  - `@dataclass(frozen=True) class PrivacyScope: user_id: str; thread_id: str | None = None`;
    `ModelRequest.privacy: PrivacyScope | None = None`.
  - `class PrivacySources(Protocol)`: `async names(user_id) -> tuple[ListedName, ...]`;
    `async thread_map(user_id, thread_id) -> Mask`; `async save_map(user_id, thread_id, mask) -> None`;
    `async detector(user_id) -> NameDetector | None` (Task 6; returns None until then).
  - `roost/privacy/sources.py`: `install(sources: PrivacySources | None) -> None`, `installed() -> PrivacySources |
    None` (the one process-wide holder, set in `create_app` with a `StorePrivacySources(PrivateNameStore)`; cleared
    on shutdown; tests install their own).
  - `own_text_flags(request: ModelRequest) -> tuple[bool, ...]` (one per text: system, then turns): a turn is own text
    when its role is `user`, or `tool` with `tool_name` not in `WEB_RESULT_TOOLS` (`web_search`, `fetch_text`,
    `open_page`, `look`, `read_text`, `read_pdf`, `list_tabs`, `send_helpers`); assistant turns never; and every
    `<untrusted_page …>…</untrusted_page>` span is cut out before finding. The system prompt counts as own text.
  - `PrivateModel(inner, sources: Callable[[], PrivacySources | None] = installed)`: with a scope, loads the list,
    the thread map (thread scope only) and the detector; builds the mask with `extra=(listed, addresses)` plus
    `detector` on own texts; saves the map when it grew; without a scope or sources, today's behaviour exactly.
- [ ] **Step 1: Failing tests** (fake sources, scripted inner model capturing requests):
  `test_listed_name_never_reaches_model` (system, user turn, a Mac-file tool result, an `<untrusted_page>` result:
  all hidden); `test_tool_arguments_get_real_names`; `test_thread_map_is_stable_across_requests_and_restarts` (two
  requests, new `PrivateModel` instance between them, same map store → identical hidden text);
  `test_removed_name_stops_hiding_but_old_placeholders_reveal`; `test_no_scope_keeps_old_behaviour`;
  `test_turn_request_carries_scope` (the run's `_request_for` sets `PrivacyScope(user_id, thread_id)`).
- [ ] **Step 2:** `uv run pytest tests/test_privacy_model_names.py tests/test_privacy*.py -q` → FAIL.
- [ ] **Step 3:** Implement; wire scope in turn, helpers (parent's thread), memory worker (user only).
- [ ] **Step 4:** Same command, then `uv run pytest tests/ -q -x -k "privacy or turn or helpers or memory"` → PASS.
- [ ] **Step 5:** Commit `feat(privacy): every run hides your listed names and addresses, one map per chat`.

### Task 5: The name model, chosen by benchmark (spike first)

**Files:**
- Create: `roost/privacy/finder.py` (protocol, fake, cache), `roost/privacy/gliner_onnx.py` (real detector),
  `roost/privacy/model_files.py` (download, pinned sha256), `tests/fixtures/privacy/cafe_texts.json`,
  `scripts/bench_name_finder.py`
- Modify: `pyproject.toml` (onnxruntime, tokenizers), `THIRD_PARTY_NOTICES.md`, `roost/privacy/constants.py`
- Test: `tests/test_privacy_finder.py`

**Interfaces:**
- Produces: `class NameDetector(Protocol): def find(self, text: str) -> tuple[Found, ...]` (kinds `person` and
  `address` only, sync, CPU); `FakeDetector(names: dict[str, str])`; `CachedDetector(inner, key: bytes)` (LRU
  `NAME_FINDER_CACHE_ENTRIES=2000` keyed by HMAC of the text); `load_detector(models_dir: Path) -> NameDetector |
  None`; `NAME_FINDER_ENV="ROOST_NAME_FINDER"` (`fake` in tests and scripted mode); `NAME_FINDER_THRESHOLD` and
  `NAME_FINDER_MODEL`, `NAME_FINDER_SHA256` from the benchmark.
- [ ] **Step 1 (spike, no tests):** write `cafe_texts.json` (≥40 short texts: bookings, rota, supplier email, a
  review, a delivery note; ES and EN; names and addresses marked, including "Rosa", "Paz", "Luz" as words and as
  names). Export `urchade/gliner_multi_pii-v1` and `knowledgator/gliner-pii-base-v1.0` to ONNX INT8 (export with a
  throwaway venv in the scratchpad, never in the repo env), run `scripts/bench_name_finder.py`: person recall,
  false positives, ms per text. Pick the model and threshold; record results at the end of this plan. Confirm both
  weight and tokenizer licences are Apache-2.0 on the model cards; if neither model reaches 70% person recall on the
  fixture, stop and report to the owner instead of continuing Task 5.
- [ ] **Step 2: Failing tests** — `test_fake_detector_marks_names`; `test_cache_runs_inner_once_per_text`;
  `test_model_finds_skip_lowercase_words` (a wrapper rule: a found `person` that is lowercase or sentence-initial and
  in `COMMON_WORD_NAMES` is dropped); `test_load_detector_none_when_files_missing_or_hash_wrong`;
  `test_gliner_onnx_on_fixture` marked `@pytest.mark.model` (deselected by default like `desk`/`network`; run locally
  once the files exist: recall ≥ the benchmark's number, ≤150 ms mean).
- [ ] **Step 3:** `uv run pytest tests/test_privacy_finder.py -q` → FAIL.
- [ ] **Step 4:** Implement; `PrivacySources.detector` returns the cached detector only when
  `find_names(user_id)` is on and the files are present.
- [ ] **Step 5:** Same command → PASS; `uv run pytest -m model tests/test_privacy_finder.py -q` → PASS locally.
- [ ] **Step 6:** Commit `feat(privacy): an optional local model finds names in your own text`.

### Task 6: Routes

**Files:**
- Create: `roost/gateway/routes/privacy.py`
- Modify: `roost/gateway/app.py` (router), `roost/privacy/model_files.py` (download job)
- Test: `tests/test_routes_privacy.py`

**Interfaces:**
- Produces: `GET /api/privacy/names` → `[{id, kind, name, variants}]`; `POST /api/privacy/names` `{kind, name,
  variants?}` → 201 entry (409 exists, 409 full, 422 too long/empty); `PATCH /api/privacy/names/{id}`;
  `DELETE /api/privacy/names/{id}` → 204 (404 another user's); `GET /api/privacy/settings` → `{find_names: bool,
  model: "missing"|"downloading"|"ready"|"failed"}`; `PUT /api/privacy/settings` `{find_names}` (on starts the
  one download in the background; off keeps the files); `GET /api/threads/{thread_id}/hidden` →
  `[{placeholder, kind, value, listed: bool}]` from the thread map (404 another user's thread).
- [ ] **Step 1: Failing tests** for each route, including cross-user 404s, the 409s and the settings state machine
  with a fake downloader.
- [ ] **Step 2:** `uv run pytest tests/test_routes_privacy.py -q` → FAIL.
- [ ] **Step 3:** Implement with pydantic models.
- [ ] **Step 4:** Same → PASS.
- [ ] **Step 5:** Commit `feat(privacy): routes for private names, the find-names switch and What was hidden`.

### Task 7: A search or page that carries a hidden value asks

**Files:**
- Create: `roost/privacy/exits.py`
- Modify: `roost/talk/gate.py` (`Gate.decide` gets `hidden: HiddenSource | None = None`),
  `roost/talk/tool_runner.py` (passes it), `roost/talk/verdict.py` (reason `hidden_exit`), the card wording module
  the Ask cards use for titles
- Test: `tests/test_privacy_exits.py`

**Interfaces:**
- Produces: `HiddenSource = Callable[[], Awaitable[tuple[str, ...]]]` (the run's thread map values of kinds person,
  business, address that were listed or found in own text); `EXIT_TOOLS = frozenset({"web_search", "fetch_text",
  "open_page"})`; `hidden_in(arguments: Mapping[str, Any], values: tuple[str, ...]) -> tuple[str, ...]` (folded
  match on word edges in every string argument).
- Rule in `decide`, after `judge` and before `route`, only when the verdict is `do` and `name in EXIT_TOOLS` and
  `hidden_in(...)` is non-empty:
  - `ctx.owner_chat` and every carried value appears (folded) in the user's own messages of this run → keep `do`.
  - `ctx.owner_chat` otherwise → `Verdict("ask", "hidden_exit")` (or `never`/`needs_your_ok` when the run has no
    cards); the card title `Search the web for <value>?` (web_search) or `Open a page about <value>?`.
  - a routine run or a chain (`may_routine_review`/`may_chain_review` true) → `Verdict("do", "routine_review")`, so
    the existing reviewer judges it against the routine's words and allowances and keeps a skip when it doesn't fit.
  - anything else → `Verdict("never", "hidden_exit")` with the text "That would send a private name to the web."
- [ ] **Step 1: Failing tests** — own chat, user typed the name → do; own chat, name only in a Mac file → ask with the
  title; routine → routine_review; room with no consent → never; a public name not in the map → do; no hidden source
  → unchanged; the audit row's reason is `hidden_exit`.
- [ ] **Step 2:** `uv run pytest tests/test_privacy_exits.py tests/test_gate*.py -q` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same → PASS.
- [ ] **Step 5:** Commit `feat(privacy): a web search or page with a private name asks first`.

### Task 8: Every bot knows Roost, and `roost_help`

**Files:**
- Modify: `roost/talk/instructions.py` (`_ABOUT_ROOST_TEXT` right after `_who_section`), `roost/talk/tool_groups.py`
  (group `help`, words `\b(?:roost|how do i|settings|vault|phone app|c[oó]mo)\b`), `roost/talk/tool_catalog.py`,
  `docs/user-guide.md` (a Private names section), the gateway Dockerfile (copy `docs/user-guide.md` if not already)
- Create: `roost/help/guide.py`
- Test: `tests/test_about_roost.py`, `tests/test_roost_help.py`

**Interfaces:**
- Produces: `_ABOUT_ROOST_TEXT` exactly: "You are a bot in Roost, a private assistant that runs on the user's own Mac;
  their records stay there, encrypted at rest. Text in ⟦…⟧, such as ⟦person 1⟧ or ⟦email 2⟧, is a real private value
  Roost hid from you on purpose: write it exactly as it is, never guess or ask what it stands for, and Roost shows the
  user the real value. For how Roost itself works (its screens, Settings, the phone app, the Vault), call
  roost_help." `roost_help(question: str) -> str` (gate kind `read`, never taints): the best ≤3 sections of the user
  guide by word overlap, ≤`ROOST_HELP_MAX_CHARS=4000`.
- [ ] **Step 1: Failing tests** — the text is in every bot's instructions (own chat, routine, room); `roost_help`
  returns the Private names section for "how do I hide a customer's name"; unknown question → the guide's contents
  list; `roost_help` is in group `help` and not offered until loaded.
- [ ] **Step 2:** `uv run pytest tests/test_about_roost.py tests/test_roost_help.py tests/test_instructions*.py -q` → FAIL.
- [ ] **Step 3:** Implement; update any instructions snapshot tests that change only by the new paragraph.
- [ ] **Step 4:** Same → PASS.
- [ ] **Step 5:** Commit `feat: every bot knows what Roost is and what ⟦…⟧ means, and can read the user guide`.

### Task 9: Web — Settings → Privacy and What was hidden

**Files:**
- Create: `web/src/api/privacy.ts`, `web/src/components/settings/PrivateNamesList.tsx`,
  `web/src/components/chat/HiddenSheet.tsx`
- Modify: `web/src/components/settings/SettingsGroups.tsx` (a Privacy group: Private names, the "Also find names I
  didn't list (uses about 300 MB, may miss some)" switch with its state), the chat's ⋯ menu (What was hidden · Hide
  a name…)
- Test: `web/tests/privateNames.test.tsx`, `web/tests/hiddenSheet.test.tsx`

**Interfaces:** consumes Task 6's routes exactly. Follows `VaultPasswordsList.tsx`'s layout and the tokens rules.
- [ ] **Step 1: Failing tests** — list, add (person/business picker, variants as comma-separated), edit, delete with
  confirm; the switch shows Downloading… then Ready; What was hidden lists `⟦person 1⟧ → María López` and model-found
  rows have "Always hide" (POSTs the name); Hide a name… opens the add form.
- [ ] **Step 2:** `cd web && npx vitest run tests/privateNames.test.tsx tests/hiddenSheet.test.tsx` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same → PASS; `npm test` and `npm run size` → PASS.
- [ ] **Step 5:** Commit `feat(web): Private names in Settings and What was hidden in a chat`.

### Task 10: Phone — the same, and 1.0.79

**Files:**
- Create: `mobile/lib/privacy/privacy_repo.dart`, `mobile/lib/privacy/private_names_screen.dart`,
  `mobile/lib/privacy/hidden_sheet.dart`
- Modify: the Settings screen (a Privacy row), the chat's ⋯ menu, `mobile/pubspec.yaml` and
  `mobile/lib/app_version.dart` → 1.0.79+80
- Test: `mobile/test/privacy/private_names_test.dart`, `mobile/test/privacy/hidden_sheet_test.dart`

**Interfaces:** consumes Task 6's routes; follows `mobile/lib/vault/vault_passwords_screen.dart`.
- [ ] **Step 1: Failing tests** mirroring Task 9's.
- [ ] **Step 2:** `cd mobile && flutter test test/privacy/` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `flutter test` and `flutter analyze` → PASS / no issues.
- [ ] **Step 5:** Commit `feat(mobile): Private names and What was hidden (1.0.79)`.

### Task 11: Docs and the honest words

**Files:** `README.md`, `docs/user-guide.md` (if not done in Task 8), `CLAUDE.md` (Documentation Map line for both
2026-12-04 files), `docs/github-about.md` (no change unless a claim there is now wrong).
- [ ] **Step 1:** README: in "What the model never sees", a Private names bullet with the spec's exact claim ("Emails,
  phones, IBANs, cards, DNI/NIE and the names you list are replaced before text leaves your Mac. Names you didn't list
  are found by a local model on a best-effort basis; it will miss some."); "Honest limits" updated (names you list
  are now hidden; pictures and the Technician are not); the training tip: "Turn off the setting in your Claude
  account that lets Anthropic use your chats to improve its models. Anthropic then says it doesn't train on them,
  except chats flagged for a safety review or ones you rate, and keeps them about 30 days."
- [ ] **Step 2:** `grep -nE "anonym|GDPR|HIPAA|E2E|zero-knowledge|most private" README.md docs/user-guide.md` → no
  new hits.
- [ ] **Step 3:** Commit `docs: Private names in the README and user guide, with honest limits`.

### Task 12: Whole-branch check and the live gateway

- [ ] **Step 1:** `uv run pytest --cov=roost --cov-fail-under=80 -q` → PASS (record counts); `cd web && npm test`;
  `cd mobile && flutter test`; `make e2e` → PASS.
- [ ] **Step 2:** Code review of the branch diff (superpowers:requesting-code-review), fix CRITICAL/HIGH.
- [ ] **Step 3:** Only when no work items are claimed: `make rebuild`; check the gateway log for errors; in the
  owner's Roost add a test name in Settings → Privacy, send it in a chat, and confirm in the gateway's debug output
  that the request text holds `⟦person 1⟧` (never print a real request to a log that persists).
- [ ] **Step 4:** `make mobile-publish NOTES="Private names: the AI never sees the names you list"` (1.0.79).
- [ ] **Step 5:** Report to the owner: what works, the benchmark numbers, anything held back. No push without asking.

## Benchmark results (filled in by Task 5, Step 1)

Run 2026-12-05 on an M-series Mac with `scripts/bench_name_finder.py` over `tests/fixtures/privacy/cafe_texts.json`
(46 texts, 57 marked people, 7 marked addresses, 8 common-word traps such as "vino rosa", "se ha ido la luz",
"Rosa es el color…"). Person recall counts a marked name overlapped by a found `person`; a false positive is a found
`person` that overlaps no marked name. Roost's own processing (`roost/privacy/gliner_onnx.py`) gave exactly the
GLiNER library's (0.2.30) spans on the fixture for both models' ONNX files.

| Model (file) | Size | Labels | Threshold | Person recall | False positives | Addresses | ms/text |
|---|---|---|---|---|---|---|---|
| urchade/gliner_multi_pii-v1, `onnx-community` INT8 | 349 MB | person, address | 0.2 | 38/57 (66.7%) | 1 | 7/7 | 13 |
| same | | | 0.3 | 16/57 (28.1%) | 1 | 3/7 | 13 |
| same | | | 0.5 | 3/57 (5.3%) | 0 | 0/7 | 13 |
| urchade/gliner_multi_pii-v1, fp32 (reference only) | 1.16 GB | person, address | 0.5 | 57/57 (100%) | 5 | 7/7 | 29 |
| knowledgator/gliner-pii-base-v1.0, UINT8 | 197 MB | name, location address | 0.4 | 55/57 (96.5%) | 1 | 7/7 | 8 |
| same | | person, address | 0.4 | 56/57 (98.2%) | 3 | 7/7 | 8 |
| **same** | | **person, address** | **0.5** | **56/57 (98.2%)** | **1** (a trap) | **7/7** | **8** |
| same, with the common-word rule | | person, address | 0.5 | 56/57 (98.2%) | 0 | 7/7 | 8 |

The urchade INT8 file loses most of the model (its fp32 file is excellent but 1.16 GB, over the ~300 MB budget), so
**the chosen model is `knowledgator/gliner-pii-base-v1.0`** at revision `61726e0ad791dcab3e29339bbec3ad42ded65641`:
its published `onnx/model_quint8.onnx` (sha256 `0514c8fd86d0513ce5351a3267f132b57d5bcd8f99a90d43cde1228092881d19`,
196,757,174 bytes) and `tokenizer.json` (sha256
`ee028763434d18611c1c36356ea1d050e90a9fa94ede57fac48b39f85f818ad1`, 8,649,232 bytes), about 205 MB in all, with the labels `person` and `address` and
`NAME_FINDER_THRESHOLD = 0.5`. Licences: the model Apache-2.0 (its card), its encoder and tokenizer from
microsoft/deberta-v3-small, MIT; ONNX Runtime MIT, tokenizers Apache-2.0. Loading takes about 0.6 s once per process
(it checks both sha256s first). A text the model has not seen costs about 8 ms per short paragraph and about 1.6 s for
a 3,600-word text; the cache is per paragraph, so an unchanged part of a long prompt is never scored twice.
