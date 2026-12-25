# Private names: the privacy pass hides people's names and street addresses (design)

Owner request, 2026-12-04: "hiding names, surnames and things would be really nice for small businesses, for bars
and cafés". The privacy pass (`docs/plans/2026-11-14-roost-privacy-pass.md`, `roost/privacy/`) already swaps emails,
phone numbers, IBANs, card numbers and DNI/NIE numbers for placeholders on every model call and puts the real values
back. This design adds **people's names** and **street addresses**, and teaches every bot what Roost is and what the
placeholders mean.

## 1. Why, and for whom

- **Who:** an everyday user, and a small business such as a café or bar. Its chats and files hold customers' names
  (bookings, orders, reviews), staff names (schedules, payroll), suppliers' contacts and the business's own address.
- **Why:** Roost's promise is "your things stay on your Mac". Today a customer's name in a booking list goes to the
  model as it is. After this, the model reads `⟦person 1⟧` and Roost shows the user the real name.
- **Not now (owner, 2026-12-04):** pitching Roost to lawyers and therapists. A research check (Fable, 2026-12-04)
  found that on a Pro/Max plan Anthropic signs no data-processing agreement, so Roost must not be sold as safe for
  client or patient files. Other model providers and API use come later.

## 2. Goals

1. **Names you list are always hidden.** Settings → Privacy → **Private names**: people and businesses (each entry
   is a *person* or a *business*, shown as `⟦person N⟧` or `⟦business N⟧`) the user adds, with any extra spellings or nicknames. Every listed name is replaced on every model call:
   chat, memories, files read from the Mac, documents, notes, web pages, PDFs, tool results, the system prompt.
   Matching ignores case and accents ("María" = "maria" = "MARIA"), respects word edges ("Ana" never hides inside
   "Banana") and covers possessives and plurals the obvious way ("María's", "Marías").
2. **Names you didn't list are caught on a best-effort basis** by a small model that runs locally (§5), **only in the
   user's own text**: their chat messages, memories, records (tasks, notes, documents, money), files read from their
   Mac and pictures' captions. It never runs on web pages, web search results, PDFs fetched from the web or a bot's
   reply that drew on them: names there are public, and hiding them would break research. Listed names are hidden
   everywhere, web text included. The app says plainly that the model may miss some.
3. **Street addresses** in Spanish and English: `Calle Mayor 12, 3ºB`, `C/ Gran Vía 5`, `Avda. de la Paz 20`,
   `Plaza Mayor 1`, `221B Baker Street`, `10 Downing St`, with an optional postcode and city after it. Rules first, the
   local model's address label second.
4. **The same placeholder for the same person all through a chat**, not just within one request, so the bot stays
   consistent across turns and the prompt cache keeps working. `⟦person 1⟧` in today's message is the same person as
   `⟦person 1⟧` yesterday in that chat.
5. **Real values come back** exactly as the privacy pass does today: in the text the user reads and in tool
   arguments, so a task, a note or a reply on a page carries the real name.
6. **Every bot knows what Roost is** (§6): a short About Roost part of its instructions, including what `⟦…⟧`
   placeholders are and that it must copy them exactly, plus a help tool for questions about the app.
7. **You can see what was hidden.** A chat's ⋯ menu has **What was hidden**: the placeholders used in this chat and
   the real values (shown to the signed-in user on any of their own devices, web and phone, like the rest of their
   records), so the user can check the filter and add a missed
   name to the list in one tap.

## 3. Non-goals

- Pictures and screenshots stay as they are (as today: a `look` paints field boxes grey but page text can show).
- **The Technician is out of scope.** Claude Code in a bot's workspace makes its own calls to Anthropic, which the
  privacy pass never sees, and it reads workspace files as they are. The README and user guide say so plainly.
- No promise that the model cannot guess who someone is from context ("⟦person 1⟧, the mayor of …").
- No lawyer/therapist marketing, and no "anonymous", "GDPR-compliant", "HIPAA" or "safe for patient files" wording
  anywhere (README, app, docs). No "E2E" or "zero-knowledge" either (CLAUDE.md).
- No change to what the existing kinds detect.

## 4. Anti-goals (it would be a failure even if it technically works)

- **The bot gets confused or breaks things.** Over-hiding ordinary words ("Rosa" the colour, "Paz" in "Avenida de la
  Paz" as part of an address is fine, but "paz" as a word must not become a person) is worse than missing a rare name.
  Listed names are hidden as given; the local model's guesses need a high enough confidence, and a name that is also a
  common word is hidden by the model only when written with a capital letter and not at the start of a sentence.
- **A real name goes out through a side door.** When the bot calls a tool that sends text off the Mac (`web_search`,
  `fetch_text`/`open_page` URLs, a connector, typing on a web page, `send_*`), Roost restores the real value as it does
  today. That is wanted for typing a booking name into a supplier's form, but **a web search or a web address that
  carries a hidden name** (a listed name, or one the local model found in the user's own text) asks the user first on
  a small card ("Search the web for María López?" Allow · Don't allow). A hidden street address counts the same way;
  a public name that came from a web page never asks. Who can say yes:
  - **Your own chat:** no card when your own messages in this run already name that person or address (the same
    idea as `owner_words`: you asked for it). Otherwise the card.
  - **A routine run:** allowed when the routine's own instructions or its allowances name that value; otherwise the
    search is skipped and kept like any routine skip (Do it · Always for this routine · Dismiss).
  - **Handoffs and rooms:** allowed when the words that started the chain name that value; otherwise a skip in the
    asking chat (Do it · Dismiss).
  Typing into a page keeps today's gate.
- **Slow chats.** The local model must not add more than about 150 ms per model call on an M-series Mac for a normal
  chat turn; it runs only on text it has not seen before (cache by a keyed hash of the text, in memory).
- **A heavy install.** No PyTorch in the gateway image. The model runs through ONNX Runtime (MIT) or on the Mac's
  existing voice service; total added download under about 300 MB, and only when the user switches it on.

## 5. How it works (decided)

- **The name list** is the user's own data: a new table, every name and spelling sealed `enc:v2` with a keyed-HMAC
  fingerprint (like `memories`), `user_id` in every query, a 404 for another user's row. Routes under
  `/api/privacy/names` (list, add, edit, delete). Web Settings and the phone's Settings both show it; the phone can
  add and delete.
- **Suggestions, never silent adds:** the bots' contacts in tasks or memories are not added automatically. **What was
  hidden** and a "Hide this name" action on a chat message let the user add a name in one tap.
- **The local name model:** `urchade/gliner_multi_pii-v1` (Apache-2.0, multilingual incl. Spanish and English,
  labels `person` and `address`), exported to ONNX INT8 and run with ONNX Runtime; the builder benchmarks
  `knowledgator/gliner-pii-base-v1.0` (Apache-2.0) against it on a small Spanish/English café test set (§7) and picks
  the better one by person recall at an acceptable false-positive rate. Its licence and its tokenizer's must be
  checked into `THIRD_PARTY_NOTICES.md`. It is **off by default** and switched on in Settings → Privacy ("Also find
  names I didn't list (uses about 300 MB, may miss some)"), which downloads the model once. Until it is on, only the
  list and the address rules work.
- **The privacy pass learns who is asking.** `PrivateModel` today sees only the request's text. It needs the user's
  name list and the chat's placeholder map, so the request carries a privacy context (user id and thread id, or the
  loaded list and map) that the gateway fills in; a call with no context (a background job with no user) hides only
  the old kinds.
- **The per-chat placeholder map** keeps value → `⟦person N⟧` / `⟦address N⟧` for each thread, sealed, so numbers stay
  the same across turns and restarts; a new value gets the next number. The old kinds keep their per-request numbering
  unless moving them to the same map is simple.
- **New placeholder kinds** `person`, `business` and `address` join `PRIVATE_KINDS`; overlaps follow today's rule (an email that
  contains a name stays one `⟦email N⟧`).

## 6. About Roost: what a bot knows about itself (decided)

- A short fixed section in every bot's instructions (`roost/talk/instructions.py`): "You are a bot in Roost, a private
  assistant that runs on the user's own Mac; their records stay there, encrypted at rest. Text in `⟦…⟧` (for example
  `⟦person 1⟧`, `⟦email 2⟧`) is a real private value Roost hid from you on purpose: use it exactly as written,
  never guess or ask what it stands for, and Roost shows the user the real value." Plain, not boastful: the bot talks
  about privacy when the user asks, not on its own.
- A read-only `roost_help` tool (in a tool group, so it costs no tokens until loaded) that answers "how do I … in
  Roost?" from `docs/user-guide.md` (searched by a few words, returning the best sections), so a bot can explain the
  Board, the phone app, the Vault, Take control, Private names and Settings instead of guessing. The user guide gets a
  Private names section.

## 7. Constraints

- CLAUDE.md applies: tests first, ≥80% coverage on new code, files ≤800 lines, frozen dataclasses, pydantic at the
  routes, no new constants outside `roost/constants/` or `roost/privacy/constants.py`, additive migration, only
  MIT/Apache/BSD/ISC/MPL/HPND dependencies (both code and model weights), tests never call a real LLM and never
  download the name model (a fake detector in tests).
- A small fixture set of café texts (bookings, a staff rota, a supplier email, a Google review, a delivery note) in
  Spanish and English, with the names and addresses marked, used by tests and by the model benchmark.
- `ROOST_PRIVACY=off` still turns the whole pass off for debugging.
- The README and user guide get honest wording only: "Emails, phones, IBANs, cards, DNI/NIE and the names you list
  are replaced before text leaves your Mac. Names you didn't list are found by a local model on a best-effort basis;
  it will miss some." Plus the training tip with Anthropic's exceptions (safety-flagged chats and feedback you send;
  about 30 days' retention).

## 8. Calls made after the builder check (Claude, 2026-12-04; the owner may overrule any)

1. The local model runs only on the user's own text, never on web content; the web-search card fires only for listed
   names and names found in the user's own text (§2.2, §4).
2. Who can say yes to that card in each kind of run follows Roost's existing patterns: your own words in your chat,
   the routine's instructions or allowances, the chain's starting words (§4).
3. What was hidden is shown on web and phone alike, like the rest of the user's records (§2.7).
4. The Technician is out of scope and documented as such (§3).
5. Each list entry is a person or a business, with its own placeholder kind (§2.1).

## 9. Left to the builder

- Exact table and column names, the migration number, route shapes and the screens' layout (following the existing
  Settings and Vault screens).
- Where the name model runs (the gateway container with ONNX Runtime, or the Mac's voice service), as long as §4's
  speed and size limits hold and no torch enters the gateway image.
- The confidence threshold, chosen from the benchmark.
- How variants are generated (possessives, plurals, surname alone, first name alone when it is unambiguous on the
  list).
- Whether the existing kinds move to the per-chat map.
- The exact wording of the web-search card.
