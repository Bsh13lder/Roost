# Names you choose: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The privacy pass never hides a name by guessing: the local name finder only suggests names, the user picks Hide or Don't hide, a hidden person can carry a short note the bot sees ("lawyer"), and a placeholder the bot writes with look-alike brackets still turns back into the real name.

**Architecture:** `roost/privacy/` keeps one mask per request; the model finder's finds stop entering the mask and are written as sealed suggestions (schema v60 `name_suggestions`). `reveal` and the streaming revealer accept `[person 3]` and other look-alike brackets for placeholders the chat's map holds. Listed names gain a sealed `note`, given to the model as one line after hiding. Web and phone Settings → Privacy → Private names show "Found in your chats".

**Tech Stack:** Python 3.12, FastAPI, aiosqlite, pydantic; React + TypeScript (web); Flutter (phone).

**Spec:** the owner's words of 2026-12-19 in chat (no separate design doc): "it suggests, you decide"; people only; no more codes in replies; the bot knows who's who by a role; numbers stay hidden as now; names it already hid by guessing come back as suggestions. The earlier design is `docs/plans/2026-12-04-roost-private-names-design.md`; this plan overrides its "a name the model found stays hidden in that chat" rule.

## Global Constraints

- Every user-content column is `enc:v2` with `user_aad(user_id, "<table>:<column>")`; every query names `user_id`; another user's id gives 404.
- Migrations are additive and versioned in `roost/db/migrations.py`; this plan adds version **60**.
- Constants live in constants modules (`roost/privacy/constants.py`, `web/src/components/privacy/constants.ts`), never inline.
- Tests never call a real LLM or download the name model (`ROOST_NAME_FINDER=fake` style fakes as the existing tests use).
- Files ≤ 800 lines, functions < 50 lines, frozen dataclasses, pydantic at every boundary.
- Screen words: plain and cozy. Never "token", "API", "placeholder" on screen (say "code" only if needed; prefer the person's name).
- Emails, phone numbers, IBANs, card and DNI/NIE numbers, street addresses and listed names keep being hidden exactly as today.
- No "E2E" or "zero-knowledge" in new text. Git: stage by name, conventional messages, no AI attribution lines.

## Review Focus

1. A page or mail containing the text "[person 3]" while the chat's map holds ⟦person 3⟧: revealing it gives the real name only in what the bot writes (as ⟦person 3⟧ would); outside text is still defused before the model reads it.
2. A streamed reply cut as "[pers" + "on 3] said": the user sees the real name, never the half code.
3. A name the user tapped Don't hide is never suggested again, whatever its case or accents.
4. A name already in Private names is never suggested.
5. The finder failing or switched off: requests run and nothing is suggested.

---

### Task 1: Storage: suggestions, notes and the one-time seed

**Files:**
- Modify: `roost/db/migrations.py` (Migration 60), `roost/privacy/store.py` (or a new `roost/privacy/suggestions.py` if store.py would pass ~300 lines), `roost/privacy/names.py` (`ListedName.note`), `roost/privacy/constants.py`, `roost/gateway/routes/privacy.py`
- Test: `tests/test_privacy_suggestions.py`, additions to the existing private-names route tests

**Interfaces:**
- Produces: `ListedName.note: str = ""`; `SuggestionStore` (or methods on `PrivateNameStore`): `suggest(user_id, finds: Iterable[tuple[str, str]]) -> None` (kind, value), `suggestions(user_id) -> tuple[Suggestion, ...]`, `hide_suggestion(user_id, suggestion_id, note: str = "") -> ListedName`, `dismiss_suggestion(user_id, suggestion_id) -> None`, `seed_from_maps(user_id) -> int`; `Suggestion(id, kind, name, seen, created_at)` frozen.

- [ ] Migration 60: `ALTER TABLE private_names ADD COLUMN note TEXT` (sealed under `private_names:note`, NULL = none); `CREATE TABLE name_suggestions (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL, name TEXT NOT NULL /* sealed name_suggestions:name */, name_key TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','dismissed')), seen INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (user_id, name_key))`; `ALTER TABLE privacy_settings ADD COLUMN suggestions_seeded INTEGER NOT NULL DEFAULT 0`.
- [ ] `name_key` is the same keyed HMAC as `private_names.name_key` (`_name_key`), so case and accents fold the same way.
- [ ] `suggest`: kind `person` only (anything else ignored); skips a value whose key is listed (any spelling of a listed name) or already a row (an open row's `seen` +1 and `updated_at`; a dismissed row untouched); names shorter than 2 letters or longer than `NAME_MAX_CHARS` ignored; at most `NAME_SUGGESTIONS_MAX` = 200 open rows (the oldest open row by `updated_at` dropped first).
- [ ] `hide_suggestion` adds the name through the same path as `add` (kind person, the note) and deletes the suggestion row; `NamesFull`/`NameExists` as `add` raises them. `dismiss_suggestion` sets state dismissed. Another user's id → `NameNotFound`.
- [ ] Note: at most `NAME_NOTE_MAX_CHARS` = 40 characters, stripped, one line; `add` and `update` take `note`; `list` returns it.
- [ ] `seed_from_maps(user_id)`: once per user (`suggestions_seeded`), for every chat map of the user, each `found` key's value (from `values`, kind person) goes through `suggest`; sets the flag even when there were none. Called by `GET /api/privacy/suggestions` before listing (cheap after the first time).
- [ ] Routes: `GET /api/privacy/suggestions` → `[{id, name, seen}]` newest `updated_at` first; `POST /api/privacy/suggestions/{id}/hide` body `{note?: str}` → the new `NameOut`; `POST /api/privacy/suggestions/{id}/dismiss` → 204. `NameIn`/`NamePatchIn` gain `note`; `NameOut` gains `note` (empty string when none). 404 text for a missing suggestion: "That suggestion is gone."
- [ ] Tests: suggest dedupes by folded key ("José" / "jose"), skips listed and dismissed, caps at 200, other user 404 on hide and dismiss, hide moves it into the list with its note, seed copies found persons from a map once and never twice, a business or address find is never suggested, note over 40 refused (422 at the route).
- [ ] Commit: `feat(privacy): name suggestions and notes on private names`

### Task 2: The privacy pass: suggest instead of hide, look-alike brackets, notes for the bot

**Files:**
- Modify: `roost/privacy/model.py`, `roost/privacy/mask.py`, `roost/privacy/stream.py`, `roost/privacy/sources.py`, `roost/privacy/constants.py`, `roost/talk/instructions.py` (`_ABOUT_ROOST_TEXT`)
- Test: `tests/test_privacy_lookalike.py`, `tests/test_privacy_suggest_pass.py`, updates to the existing privacy model tests that expected model finds to be hidden

**Interfaces:**
- Consumes: Task 1's `suggest`, `ListedName.note`.
- Produces: `PrivacySources.suggest(user_id, finds) -> None` (best effort; an error is logged by type only).

- [ ] In `_scoped_plan`, the model finder's finds are recorded but no longer enter the mask; `kept` (the old found keys) no longer hides anything. A chat's old map entries stay in `revealing`, so old placeholders still turn back into names. After the request is prepared, the recorded person finds are passed to `sources.suggest` (outside the worker thread; never blocks the call on failure).
- [ ] `reveal` also turns `[person 3]`, `【person 3】`, `〔person 3〕` and a mixed pair such as `⟦person 3]` into the value, only when the canonical `⟦person 3⟧` is in the given mask (`LOOKALIKE_OPENS`, `LOOKALIKE_CLOSES` constants); an unknown one stays as written. Same for every kind in `PRIVATE_KINDS`.
- [ ] `DeltaRevealer` holds text after any look-alike opening bracket under the same `could_be_placeholder` rule, so a code cut across chunks is revealed whole.
- [ ] `reveal_args` uses the same `reveal`, so a tool argument with `[person 3]` gets the real name.
- [ ] Notes: after hiding, when any listed name with a note has its placeholder in the hidden request, the system text ends with one line: `Who the hidden names are: ⟦person 3⟧ is the user's lawyer; ⟦person 5⟧ is …` (`NOTES_LINE_LEAD`, the note itself passed through `hide` so it can't carry a private value). No line when no such name appears.
- [ ] `_ABOUT_ROOST_TEXT`: add "Copy it with the same ⟦ ⟧ brackets."
- [ ] Tests: the six bracket forms reveal, an unknown look-alike stays, streaming "[pers"+"on 3] hi" reveals, page text "[person 3]" is defused before the model but a model reply with it reveals; a model-found name is not hidden in the request and `suggest` gets it; a listed name with a note adds the line, without a note no line; finder raising → no suggestions, request still runs.
- [ ] Commit: `fix(privacy): the name finder suggests instead of hiding, and look-alike codes show real names`

### Task 3: Web, phone and words

**Files:**
- Modify: `web/src/components/settings/PrivateNamesList.tsx` (or a new `SuggestedNames.tsx` beside it), `web/src/api/privacy.ts`, `web/src/components/privacy/constants.ts`, the Find names switch's description; `mobile/lib/privacy/private_names_screen.dart`, `privacy_repo.dart`, `privacy_models.dart`, `privacy_group.dart`; `mobile/pubspec.yaml` version 1.0.91+92; `docs/user-guide.md`; `CLAUDE.md` map entry; this plan's as-built line
- Test: web unit tests beside the components; `mobile/test/privacy/…`

- [ ] Private names shows a "Found in your chats" section above the list when there are suggestions: each row the name, "seen N times" when N > 1, and **Hide** · **Don't hide**. Hide opens a one-line "Who is this? (optional)" field (40 characters, e.g. "my lawyer") with Hide; Don't hide removes the row at once.
- [ ] Each listed name shows its note under it and the edit form has the same "Who is this?" field.
- [ ] Find names' description: "Roost looks for people's names in what you write and suggests them here. Nothing is hidden until you tap Hide."
- [ ] The phone screen does the same (Hide asks for the note in a small sheet).
- [ ] `docs/user-guide.md` Private names section updated in the same words.
- [ ] Tests: web renders suggestions, Hide posts with the note, Don't hide posts dismiss and the row leaves; phone equivalents; web `npm run size` within budget.
- [ ] Commit: `feat: suggested names on web and phone, and notes on private names`

As built (2026-12-19): web `SuggestedNames.tsx` (Found in your chats, Hide with a Who is this? note, Don't hide), the note field in `NameSheet` and under each listed name, the Find names description under its switch; phone 1.0.91+92 does the same (`private_names_screen.dart`, a small note sheet, `nameSuggestionsProvider`); user guide updated.
