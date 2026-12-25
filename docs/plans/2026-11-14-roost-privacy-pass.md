# The privacy pass (owner, 2026-11-14)

The owner, after the checkup: "we love privacy, how do we make it more private, less info to the LLM".
The checkup found that every model step sends memories, Vault account labels, whole page text and the
newest screenshot, and that nothing redacted the live transcript or tool results (the memory secret
filter only stops a secret from being *saved*).

## P1 — contact details and account numbers never reach a model (built)

- `roost/privacy/detect.py` finds emails, phone numbers (a `+` number of 8–15 digits, or a grouped
  national number of 9–15 digits with spaces, dashes or brackets), IBANs (only with a valid mod-97
  check), card numbers (only with a valid Luhn check) and Spanish DNI/NIE numbers (only with the right
  letter). Dates, times, amounts, IP addresses, versions, order numbers and timestamps stay.
- `roost/privacy/mask.py` builds one mask per model request from its system prompt and every turn:
  the same value is the same placeholder all through it (`⟦email 1⟧`, `⟦phone 2⟧`, `⟦iban 1⟧`,
  `⟦card 1⟧`, `⟦id 1⟧`), numbered by first sight. Text that already holds `⟦`/`⟧` (a page trying to pose
  as a placeholder) has them turned into plain brackets first.
- `roost/privacy/model.py`: `PrivateModel` wraps any `Model`. The provider gets the hidden request;
  the caller gets the model's text with real values (`DeltaRevealer` holds a placeholder cut across two
  streamed chunks) and tool calls whose arguments have real values, before the gate judges them. So you
  read real values, `type` types the real address, `search_chat` searches the real text, and the gate's
  contact and owner-words rules see exactly what they saw before.
- `make_model` and `make_worker_model` (`roost/llm/registry.py`) wrap every model, so bot runs,
  helpers, memory capture, summaries, the create / owner-words / auto-review / standing checks, lessons,
  teach drafts and voice correction all go through it. `ROOST_PRIVACY=off` turns it off (debugging only).
- The mask lives for one request only: nothing is kept between calls, runs or users. A model can only
  name a placeholder it was given in that request, so the request's own mask always reveals it.
- Vault: site logins: an account label that is an email address reaches the model as a placeholder,
  so a bot still tells two accounts apart and types the right one.

Not covered by P1: images. A look's screenshot paints field boxes grey but can still show page text,
and your chat pictures go as they are.

## P2 — screenshots only when asked (built, owner's OK 2026-11-14)

`look` is text only by default (`LookIn.picture` False): the numbered controls, the areas and the page text.
`picture=true` adds the masked picture for images, charts and layout. Another app in front still always
sends its whole-screen picture (`runner_desktop.py`), since it has no text summary.

## P3 — memories by relevance (built)

"What I remember" holds the pinned memories, the ones that match the request and the
`MEMORY_PROMPT_IMPORTANT_MAX` (3) most important, no longer everything that fits the budget, and says
how many more `recall` can find (`MEMORY_MORE_TEXT`).

## P4 — Private mode per bot (built)

Schema v49 `bots.private_mode` (plaintext, off), `PUT /api/bots/{id}/private-mode` (`{"on": bool}`,
`roost/gateway/routes/private_mode.py`), `private_mode` on every bot JSON. On: the run sends
`PRIVATE_MEMORY_TEXT` instead of memories, only the newest `PRIVATE_HISTORY_MESSAGES` (12) messages and
no chat summary (`roost/talk/turn.py`), and `MemoryHooks.after_run` runs neither capture nor a summary.
`remember` and `recall` still work when the person asks. The switch leads "What it knows" in the bot's
Settings on the web (`PrivateModeSwitch.tsx`) and the phone (`bot_settings_page.dart`).

## Later

- P5 — a local summariser on the Mac for chat summaries (and capture), so history is never sent just to
  be summarised: mlx-lm in the voice service with a small open model. **Skipped by the owner (2026-11-15).** (It needed a ~1 GB
  download, a change to the voice service, and summaries of lower quality than Haiku's).
