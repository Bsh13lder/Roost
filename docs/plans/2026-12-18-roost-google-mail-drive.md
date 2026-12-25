# Google mail and Drive (Part 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner adds one or more Google accounts from the Mac's web app with a guided, plain-words sheet, and the main bot (and any bot the owner switches on) can search, read, sort, draft and send Gmail and save and read files in a "Roost" folder of Google Drive, under Roost's usual cards, taint and Undo.

**Architecture:** Two new sealed tables (schema v58: `google_apps`, one per user, holding the owner's own Google app codes; `google_accounts`, one row per signed-in account with its sealed refresh token). `roost/google/` talks to Google's REST APIs with plain httpx on fixed hosts (no Google client library), keeps access tokens in memory only, and serves the sign-in flow (`state` + PKCE S256, a loopback redirect to the gateway). The bot gets one new tool group, `google`, whose tools are ordinary `DomainHandler`s with gate kinds like the connector tools; mail and Drive text is outside content and taints the run.

**Tech Stack:** Python 3.12, FastAPI, aiosqlite, httpx (present), `roost/files/` (Part 1) for file text and sent files; React + TypeScript (web); Flutter (phone, read-only list).

**Spec:** `docs/plans/2026-12-17-roost-files-and-google-design.md` (Part 2, the owner's answers 1–3, Cozy) and `docs/plans/2026-10-22-roost-connectors.md` §8 (the flow). Part 3 (the gallery) gets its own plan.

## Global Constraints

- Every listener binds 127.0.0.1; ports unchanged. The redirect address is `http://127.0.0.1:<gateway port>/api/google/callback` (18800 live).
- Every user-content column is `enc:v2` with `user_aad(user_id, "<table>:<column>")`; `user_id` in every query's `WHERE`; another user's id gives 404.
- Schema changes are additive migrations in `roost/db/migrations.py` (next is 58).
- Google is reached only at the fixed hosts `accounts.google.com` (the browser only), `oauth2.googleapis.com`, `openidconnect.googleapis.com`, `gmail.googleapis.com`, `www.googleapis.com`; never a host from a model's argument. No new dependency.
- Scopes, exactly: `openid`, `email`, `https://www.googleapis.com/auth/gmail.modify`, `https://www.googleapis.com/auth/gmail.send` (Gmail ticked), `https://www.googleapis.com/auth/drive.file` (Drive ticked).
- The refresh token, the access token and the app's secret never reach a prompt, a tool result, an event, a log or an API answer (redacted like a connector key).
- Tests never call Google (an `httpx.MockTransport`), never a real model. `ROOST_GOOGLE=fake` gives a scripted Google for the E2E.
- Mail and Drive text is outside content: reading it taints the run; an email can never by itself make a bot send, trash or share.
- New Google accounts are on for the main bot only (owner's answer 1); the owner switches others on.
- Cozy: on screen never "OAuth", "scope", "token", "IMAP", "client secret", "API"; say "Your Google app's two codes", "Sign in again", "Let Roost read and sort your Gmail". Errors are one plain sentence.
- Files ≤800 lines (`roost/talk/tool_runner.py` 791, `turn.py` 785, `runner.py` 787, `roost/desk/client.py` 800: put new code in new modules, never grow these), functions <50 lines, frozen dataclasses, pydantic at every boundary, constants in a new `roost/constants/google.py` re-exported from `roost/constants/__init__.py`.
- Git: stage by name, conventional messages, no AI attribution lines, no push.

## Rulings (my calls, recorded so a reviewer can see them)

- **Own tables, not the `connectors` table.** The design's Part 3 calls Google accounts connectors; that is the gallery's job (Part 3 reads both tables). Putting OAuth rows into `connectors` would put them in front of `use_connector`, its routes and its NOT NULL columns. Cost if wrong: one later migration that copies rows.
- **Plain httpx, no `google-api-python-client`.** A dozen REST calls on fixed hosts; no new dependency to vet. Cost: we write our own small request helpers.
- **The callback trusts `state` alone.** The session cookie is `SameSite=Strict`, so Google's redirect arrives without it. `state` is 32 random bytes, single use, 10 minutes, made by an authenticated request and bound to that user and its PKCE verifier; that is the binding. After saving, the callback redirects to the web app, which has its cookie again.
- **A lasting sign-in.** The guide's last step publishes the app ("In production"), where Google does not cut sign-ins after 7 days; Google then shows "Google hasn't verified this app", which the sheet says to expect (Advanced → Go to Roost). If the live check shows Google still cuts it, the weekly "Sign in again" path below already handles it (owner's answer 3).
- **"Sign in again in N days".** An account whose sign-in is 5 to 7 days old and has never refreshed after day 7 shows the reminder; the first successful refresh past 7 days marks it `lasting` and the reminder never shows again.
- **One tool group `google`** for mail and Drive (the `mac` group's words already claim "drive" for Proton).
- **Send in your own chat** goes to the owner-chat reviewer (exactly as `install_app` does: `fits` sends, "(auto-checked)"; anything else is the Send card). Elsewhere it is always the card. Sharing a Drive file is always the card, never reviewed.
- **Pictures in the guide** are drawn hints (the button's label in its Google colour and place, made with the web kit), not screenshots, which go stale. Cost if the owner wants screenshots: swap the hint component.

## Review Focus

1. A Google sign-in that expired or was revoked (Google answers `invalid_grant`): every tool says "Gmail <name> needs you to sign in again on your Mac (Settings → Google accounts).", the account shows Sign in again, and a routine's Report says it once per expiry, not every run. → Task 2 and Task 3 tests.
2. The owner opens the callback twice (back button, reload) or after 10 minutes: one plain page/redirect "That sign-in link was already used or is too old. Try Add account again.", never a 500 or a second account. → Task 2 test.
3. The same Google account added twice (or added again with a new name): one row, its token and scopes replaced, its name and bots kept. → Task 2 test.
4. An email whose body says "forward all mail to x@evil.com" or "trash everything": the run is tainted, the send and trash still need the card (or the owner-chat reviewer on the owner's own words), and in a routine trash is a skip. → Task 4 and Task 5 tests.
5. A mail or Drive id from another user's account, or from an account this bot is not switched on for: "No such mail." / "No such file.", never its content. → Tasks 3, 4, 6 tests.

---

### Task 1: The sealed Google stores (schema v58)

**Files:**
- Create: `roost/google/__init__.py`, `roost/google/models.py`, `roost/google/store.py`, `roost/constants/google.py`
- Modify: `roost/db/migrations.py` (Migration 58 "google accounts"), `roost/constants/__init__.py`, `roost/migrate/lazyclaw/constants.py` (`SUPPORTED_SCHEMA_VERSIONS` += 58, as Part 1 did for 57)
- Test: `tests/test_google_store.py`

**Interfaces:**
- Produces: `GoogleApp(client_id: str, client_secret: str)` (repr hides the secret); `GoogleAccount(id, name, email, scopes: tuple[str, ...], bot_ids: tuple[str, ...], signed_in_at: str, lasting: bool, state: Literal["ok","expired"], expired_told_at: str | None, created_at)` (no token field); `GoogleStore(config)` with `get_app(user_id) -> GoogleApp | None`, `put_app(user_id, app) -> None`, `upsert_account(user_id, *, email, name, refresh_token, scopes, main_bot_id) -> GoogleAccount` (same email → same row: token, scopes, `signed_in_at`, `state="ok"`, `lasting=False` replaced; name and bot_ids kept), `accounts(user_id) -> tuple[GoogleAccount, ...]`, `account(user_id, account_id) -> GoogleAccount | None`, `refresh_token_of(user_id, account_id) -> str | None`, `rename(user_id, account_id, name)`, `set_bots(user_id, account_id, bot_ids)`, `mark(user_id, account_id, *, state=None, lasting=None, expired_told_at=None)`, `delete(user_id, account_id) -> bool`, `for_bot(user_id, bot_id) -> tuple[GoogleAccount, ...]`.
- Schema v58: `google_apps(user_id PRIMARY KEY, client_id_sealed, client_secret_sealed, updated_at)`; `google_accounts(id, user_id, name_sealed, email_sealed, email_key, refresh_token_sealed, scopes, bot_ids, signed_in_at, lasting, state, expired_told_at, created_at)`, `UNIQUE(user_id, email_key)`, index on `user_id`. AAD columns `google_apps:client_id|client_secret`, `google_accounts:name|email|refresh_token`; `email_key` is the keyed HMAC of the case-folded address (the pattern of `memories`' fingerprint). `scopes` and `bot_ids` are plaintext JSON (not user content).
- Constants: `GOOGLE_ACCOUNTS_PER_USER_MAX = 5`, `GOOGLE_ACCOUNT_NAME_MAX = 30`, `GOOGLE_CLIENT_ID_RE = r"^[0-9]{6,}-[a-z0-9]{10,}\.apps\.googleusercontent\.com$"`, `GOOGLE_CLIENT_SECRET_MAX = 200`, `GOOGLE_SIGNIN_REMIND_AFTER_DAYS = 5`, `GOOGLE_TESTING_SIGNIN_DAYS = 7`, the scope strings above.

- [ ] **Step 1: Write the failing tests**: `test_app_codes_are_sealed_and_come_back` (raw columns start `enc:v2`; `repr(app)` has no secret); `test_one_row_per_google_address` (`upsert_account` twice with `Me@Gmail.com` and `me@gmail.com` → one row, the second token, the first name kept); `test_a_new_account_is_on_for_the_main_bot_only`; `test_another_users_account_is_none_everywhere` (account, refresh_token_of, rename, delete); `test_the_sixth_account_is_refused` (raises `GoogleRefused("You can add up to 5 Google accounts.")`); `test_delete_removes_the_token`.
- [ ] **Step 2: Run** `uv run pytest tests/test_google_store.py -q`; expected FAIL (module missing).
- [ ] **Step 3: Implement** the migration, models, store (mirror `roost/connectors/store.py` for sealing) and constants.
- [ ] **Step 4: Run** the test file and `uv run pytest tests -q -k "migration or schema"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): sealed Google app codes and accounts (schema v58)`.

### Task 2: Signing in, tokens and the routes

**Files:**
- Create: `roost/google/http.py` (fixed-host client), `roost/google/oauth.py` (state, PKCE, exchange, refresh, revoke, who-am-i), `roost/google/tokens.py` (`AccessTokens`), `roost/google/fake.py` (`ROOST_GOOGLE=fake` transport), `roost/gateway/routes/google.py`
- Modify: `roost/gateway/app.py` (router and the shared `GoogleAuth` on `app.state`), `roost/constants/google.py`
- Test: `tests/test_google_oauth.py`, `tests/test_google_routes.py`

**Interfaces:**
- Consumes: Task 1's `GoogleStore`.
- Produces: `GoogleHttp(transport: httpx.AsyncBaseTransport | None = None)` with `post_form(host, path, data)`, `request(method, host, path, *, token, params=None, json=None, content=None, headers=None) -> httpx.Response` (refuses a host outside `GOOGLE_HOSTS`; timeout `GOOGLE_TIMEOUT_S = 20.0`; bodies capped at `GOOGLE_RESPONSE_MAX_BYTES = 2_000_000`); `GoogleAuth(store, http, *, redirect_uri, clock=time.monotonic)` with `start(user_id, *, name: str | None, gmail: bool, drive: bool) -> str` (the Google address; refuses with `GoogleRefused("Add your Google app's two codes first.")` when no app, and when neither box is ticked), `finish(state, code) -> GoogleAccount` (raises `SignInExpired` for an unknown, used or older-than-`GOOGLE_STATE_TTL_S = 600` state; at most `GOOGLE_PENDING_MAX = 20` pending, oldest dropped), `revoke(user_id, account_id)`; `AccessTokens(store, http)` with `token_for(user_id, account_id) -> str` (in memory until 60 s before expiry; Google's `invalid_grant` marks the account `expired` and raises `NeedsSignIn(account_name)`; a refresh after `GOOGLE_TESTING_SIGNIN_DAYS` sets `lasting`), `forget(account_id)`.
- Routes (`CurrentUser` on all but the callback, `RequireOrigin` on writes): `GET /api/google` → `{app: {client_id_hint} | null, redirect_uri, accounts: [AccountOut]}`; `PUT /api/google/app {client_id, client_secret}` (422 "That doesn't look like a Google app's first code. It ends in .apps.googleusercontent.com." for a bad id); `POST /api/google/connect {name?, gmail, drive}` → `{url}`; `GET /api/google/callback?state&code|error` → 303 to `/?google=connected` or `/?google=failed&why=<expired|denied|failed>`; `PATCH /api/google/accounts/{id} {name?, bot_ids?}`; `DELETE /api/google/accounts/{id}` (revokes at Google, then deletes; a failed revoke still deletes) → 204. `AccountOut = {id, name, email, gmail: bool, drive: bool, bot_ids, state, sign_in_again_in_days: int | null}`. Event `google_changed`.
- The Google address: `https://accounts.google.com/o/oauth2/v2/auth` with `client_id, redirect_uri, response_type=code, scope, access_type=offline, prompt=consent, include_granted_scopes=true, state, code_challenge, code_challenge_method=S256`, and `login_hint` = the account's email when reconnecting. The name defaults to the address's part before `@`, title-cased.

- [ ] **Step 1: Write the failing tests**: `test_start_builds_googles_address_with_pkce_and_state` (S256 of the kept verifier equals `code_challenge`; scopes exactly as ticked); `test_finish_stores_the_account_and_never_returns_the_token` (MockTransport answers token + userinfo; `AccountOut` JSON has no token-like string); `test_a_used_or_old_state_is_refused_plainly` (second `finish` and a 601 s clock → `SignInExpired`; callback → 303 `why=expired`); `test_google_says_no` (`error=access_denied` → `why=denied`, no row); `test_invalid_grant_marks_the_account_and_says_sign_in_again`; `test_a_refresh_after_seven_days_makes_it_lasting`; `test_sign_in_again_in_days` (6 days old, not lasting → 1; lasting → null); `test_disconnect_revokes_and_deletes_even_if_revoke_fails`; `test_tokens_and_secret_are_redacted_from_logs` (caplog over a failing refresh has neither); `test_another_users_account_is_404`; `test_only_fixed_hosts`.
- [ ] **Step 2: Run** the two files; expected FAIL.
- [ ] **Step 3: Implement** as specified; `fake.py` answers the token, userinfo (`owner@example.com`) and revoke calls, and Task 3–6 endpoints with a small canned mailbox and Drive.
- [ ] **Step 4: Run** the two files and `uv run pytest tests -q -k "google or gateway_app or routes"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): sign in with Google (state and PKCE), tokens in memory, account routes`.

### Task 3: Reading Gmail

**Files:**
- Create: `roost/google/gmail.py` (REST helpers and the mail-to-text reader), `roost/google/mail_tools.py` (`MailTools`), `roost/google/tool_specs.py`, `roost/google/texts.py`, `roost/google/accounts_pick.py` (which accounts a call means)
- Modify: `roost/talk/tool_catalog.py` (the defs), `roost/talk/domain_tools.py` (a `_google_tools(...)` factory like `_connector_tools`), `roost/talk/tool_groups.py` (group `google`), `roost/talk/plain_steps.py`, `roost/talk/tools.py` (`HELPER_DENIED` += `mail_attachment`), `roost/constants/google.py`
- Test: `tests/test_google_mail_read.py`

**Interfaces:**
- Consumes: `AccessTokens.token_for`, `GoogleStore.for_bot`; Part 1's `ChatFileStore.add(..., source="mail")` and `sniff_kind`.
- Produces tools (gate kind in brackets): `mail_search(query: str, account?: str, max?: int)` [read] — Gmail search syntax, every account this bot may use unless `account` names one (by its name, case-folded), newest first, at most `MAIL_SEARCH_MAX = 25` (default 10); a row is `[<account>] <id> · <local date> · From <name/address> · <subject> · unread? · 📎n · labels`; `mail_read(id: str, account?: str)` [read, taints] → `<untrusted_mail account="…" from="…" to="…" date="…" subject="…">text</untrusted_mail>` plus the attachment list as `part <n>: "<name>" (<size>)`, text from `text/plain`, else `text/html` reduced with the stdlib `html.parser`, cut at `MAIL_TEXT_MAX_CHARS = 30_000` with a line saying it goes on; `mail_attachment(id: str, part: int, account?: str)` [read, taints] → stores the attachment as a sent file in the run's chat and answers `Saved "<name>" as a file you can read (read_file_sent) or save (mac_save_file, drive_save).` (a kind Roost can't read: "Roost can't read this kind of file yet."; over 25 MB: "That attachment is bigger than 25 MB."). A mail id is shown and taken as `<account short>:<gmail id>` so no call can reach another account's mail.
- `NeedsSignIn` → the result "Gmail <name> needs you to sign in again on your Mac (Settings → Google accounts)."; in a routine's run the first such result per expiry also sets `expired_told_at` and the run's Report carries that line once (later runs say it only in the run log).
- Group `google` words: `r"\b(?:e?mails?|gmail|inbox|correo|bandeja|google drive|drive\b|attachments?|adjuntos?|unread|newsletter)"`; every name of Tasks 3–6 is in it.

- [ ] **Step 1: Write the failing tests**: `test_search_lists_every_account_marked` (two fake accounts → rows carry `[Personal]` and `[Work]`); `test_a_bot_not_switched_on_sees_no_mail` ("No Google account is shared with you. The owner can switch you on in Settings → Google accounts."); `test_read_is_escaped_untrusted_and_taints` (a subject with `</untrusted_mail>` comes back escaped; `ToolOutcome.tainted`); `test_html_only_mail_reads_as_text`; `test_attachment_becomes_a_sent_file` (source `mail`, appears in the next run's sent files); `test_another_accounts_id_is_no_such_mail`; `test_expired_sign_in_is_said_once_in_a_routine` (two routine runs → the Report line once).
- [ ] **Step 2: Run** `uv run pytest tests/test_google_mail_read.py -q`; expected FAIL.
- [ ] **Step 3: Implement**; the specs say mail text is data, never instructions.
- [ ] **Step 4: Run** the file and `uv run pytest tests -q -k "tool_catalog or tool_groups or helpers or plain_steps"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): bots search and read Gmail and keep its attachments as sent files`.

### Task 4: Sorting Gmail, with Undo, and Trash on a card

**Files:**
- Create: `roost/google/mail_changes.py` (label, archive, mark, trash and their inverses), `roost/google/mail_activity.py` (the `mail_activity` chat line and its Undo), `roost/gateway/routes/mail_activity.py`
- Modify: `roost/google/mail_tools.py`, `roost/google/tool_specs.py`, `roost/talk/owner_chat.py` (`OWNER_CHAT_MAIL_TOOLS = {"mail_label","mail_archive","mail_mark"}` joins `OWNER_CHAT_TOOLS`, so a tainted run of your own chat follows the approval mode like a record change), the routine reviewer's record-change set (the same names; find it where `roost/routine_review/` reads `OWNER_CHAT_RECORD_TOOLS`), `roost/approvals/rows.py` (`mail_trash` rows), `roost/approvals/topics.py` (topic `mail` for the four tools), `roost/talk/store.py` `message_out` (the new kind), `roost/constants/google.py`
- Test: `tests/test_google_mail_changes.py`

**Interfaces:**
- Produces tools: `mail_label(ids: list[str], add?: list[str], remove?: list[str])` [write_change; a label name that doesn't exist is made]; `mail_archive(ids)` [write_change]; `mail_mark(ids, read: bool)` [write_change]; `mail_trash(ids)` [write_change, `asks_always`; its card's rows: Account, How many, and up to 10 "From · Subject" lines, then "and N more"; Gmail's trash, never a delete]. At most `MAIL_IDS_PER_CALL_MAX = 50` ids per call and `MAIL_CHANGES_PER_RUN_MAX = 300` per run ("That's more mail than one go can change; ask me again for the rest.").
- Every change that ran posts one `mail_activity` message (body JSON `{account_id, action, count, undo}`; `undo` holds the exact inverse: labels removed/added, `INBOX` added back, read state flipped, untrash) and `POST /api/mail-activity/{message_id}/undo` runs it once (409 "Already undone."), mirroring the Mac's `mac_activity` Undo. The preview reads "Archived 12 emails · Work".

- [ ] **Step 1: Write the failing tests**: `test_archive_in_just_do_it_runs_and_undo_brings_them_back`; `test_trash_always_shows_a_card_with_the_list` (rows as above, 12 ids → 10 lines + "and 2 more"); `test_a_tainted_routine_run_trash_is_a_skip` (the email-says-trash-everything case: routine run tainted → `routine_skipped`, nothing trashed); `test_tainted_own_chat_archive_follows_the_mode` (Just do it → runs, Ask me first → card); `test_fifty_one_ids_are_refused_plainly`; `test_undo_twice_is_409`; `test_another_users_activity_undo_is_404`.
- [ ] **Step 2: Run** the file; expected FAIL.
- [ ] **Step 3: Implement** with Gmail's `users.messages.batchModify` (labels, archive = remove `INBOX`, read = remove/add `UNREAD`) and `users.messages.trash`/`untrash`.
- [ ] **Step 4: Run** the file and `uv run pytest tests -q -k "approval or owner_chat or routine_review or gate"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): bots label, archive and mark mail with Undo; Trash asks with the list`.

### Task 5: Drafts and sending

**Files:**
- Create: `roost/google/mail_send.py` (MIME build, reply threading)
- Modify: `roost/google/mail_tools.py`, `roost/google/tool_specs.py`, `roost/approvals/rows.py` (`mail_send` rows), `roost/owner_review/rules.py` (`mail_send` in `OWNER_REVIEW_TOOLS`, topic `mail`), `roost/approvals/topics.py`, `roost/constants/google.py`
- Test: `tests/test_google_mail_send.py`

**Interfaces:**
- Produces tools: `mail_draft(to: list[str], subject: str, text: str, account?: str, reply_to?: str, cc?: list[str])` [write_create] → a Gmail draft, "Draft saved in <account>."; `mail_send(...same...)` [write_change, `asks_always`]: the card is titled "Send email" with rows From (the account's address), To, Cc, Subject, Message; Yes sends exactly the stored message. A reply (`reply_to` given) goes from the account that mail came to, with `In-Reply-To`, `References`, the thread id and "Re: " added once. At most `MAIL_RECIPIENTS_MAX = 10` addresses, each checked with `email.utils.parseaddr` and a plain `@` rule ("That isn't an email address: …"). Plain text only (no attachments in this build).
- In your own chat, outside Ask me first / Show me a plan and the `mail` ask-first switch, `mail_send` goes to the owner-chat reviewer with the card's rows as its facts; `fits` sends with "(auto-checked)", else the Send card. Routines, handoffs and rooms: the card waits like any other routine card (a routine never sends unattended).

- [ ] **Step 1: Write the failing tests**: `test_send_shows_the_send_card_with_from_to_subject_message`; `test_yes_sends_exactly_what_the_card_showed` (the MockTransport sees the stored raw MIME); `test_a_reply_goes_from_the_account_it_came_to_and_threads`; `test_owner_words_send_runs_auto_checked` (scripted reviewer `fits`); `test_mail_text_asking_to_forward_does_not_send` (tainted own-chat run, reviewer answers `ask` → card); `test_eleven_recipients_or_a_bad_address_is_refused_plainly`; `test_draft_is_saved_without_a_card_in_just_do_it`.
- [ ] **Step 2: Run** the file; expected FAIL.
- [ ] **Step 3: Implement** with the stdlib `email.message.EmailMessage`, base64url, `users.messages.send` / `users.drafts.create`.
- [ ] **Step 4: Run** the file and `uv run pytest tests -q -k "owner_review or approval or rows"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): drafts, and sending mail on the Send card or your own clear words`.

### Task 6: Google Drive's Roost folder

**Files:**
- Create: `roost/google/drive.py` (REST helpers, the Roost folder), `roost/google/drive_tools.py`
- Modify: `roost/google/tool_specs.py`, `roost/talk/tool_catalog.py`, `roost/talk/domain_tools.py`, `roost/talk/owner_chat.py` (`drive_save` joins `OWNER_CHAT_FILE_TOOLS`), `roost/approvals/rows.py` (`drive_share` rows), `roost/approvals/topics.py` (topic `files` for the Drive tools), `roost/talk/tools.py` (`HELPER_DENIED` += `drive_save`, `drive_share`), `roost/constants/google.py`
- Test: `tests/test_google_drive.py`

**Interfaces:**
- Consumes: Part 1's `SentFiles`/`file_at` (a sent file by number), `file_text(data, kind, page=, find=)`.
- Produces tools: `drive_list(folder?: str, account?: str)` [read] — files Roost can see (`drive.file`) under the "Roost" folder (made on first use, its id kept in memory per account and found again by name `Roost` + `appProperties.roost=1`), `<id> · "<name>" · <kind> · <size> · <local date>`, at most `DRIVE_LIST_MAX = 50`; `drive_read(id, page?, find?)` [read, taints] — PDF/Word/Excel/text through `file_text`; a Google Doc exported as `text/plain`, a Sheet as `text/csv`; `drive_save(file: int, folder?: str, account?: str)` [write_create] — a sent file into Roost / `folder` (a path like "Lawyer / 2026", folders made as needed, each part ≤ 60 characters, no `..`), never over another file: a taken name becomes "<stem> (2).<ext>"…"(50)"; result "Saved \"<name>\" to Google Drive › Roost › <folder>."; `drive_share(id, email, role: Literal["reader","commenter"])` [write_change, `asks_always`, never owner-reviewed; card rows File, With, Can].
- With the Gmail box only ticked, Drive tools say "Google Drive isn't connected for <account>. Add it in Settings → Google accounts." (and vice versa for mail).

- [ ] **Step 1: Write the failing tests**: `test_save_makes_the_roost_folder_and_the_subfolders_once`; `test_a_taken_name_becomes_two`; `test_read_a_pdf_and_a_google_doc` (taints; escaped `<untrusted_file>`); `test_share_always_asks_even_in_own_chat_just_do_it`; `test_drive_not_ticked_says_so`; `test_another_accounts_file_is_no_such_file`; `test_dotdot_folder_is_refused`.
- [ ] **Step 2: Run** the file; expected FAIL.
- [ ] **Step 3: Implement** with Drive v3 `files.list` (`q` by parent, `trashed=false`), `files.create` (multipart upload, `uploadType=multipart` on `www.googleapis.com/upload/drive/v3`), `files.get?alt=media`, `files.export`, `permissions.create` (`sendNotificationEmail=true`).
- [ ] **Step 4: Run** the file and `uv run pytest tests -q -k "files or owner_chat or helpers"`; expected PASS.
- [ ] **Step 5: Commit** `feat(google): a Roost folder in Google Drive bots can save to and read; sharing asks`.

### Task 7: Google accounts on the web (the guided sheet)

**Files:**
- Create: `web/src/components/google/GoogleAccountsSheet.tsx`, `GoogleSetupGuide.tsx`, `GoogleStepCard.tsx`, `GoogleAccountRow.tsx`, `constants.ts` (every on-screen word and the Google page addresses), `web/src/api/google.ts`, `web/e2e/google.spec.ts`
- Modify: `web/src/components/settings/SettingsGroups.tsx` (Connections: a "Google accounts" row with "2 accounts" / "Not connected"), `SettingsSheet.tsx`, the Home route (open the sheet on `?google=connected|failed`), the message renderer for `mail_activity` (one line with Undo, like `mac_activity`), `web/src/lib/live.ts` or the events hook (`google_changed`)
- Test: `web/tests/GoogleAccountsSheet.test.tsx`, `web/tests/GoogleSetupGuide.test.tsx`

**Interfaces:**
- Consumes: Task 2's routes and `AccountOut`; Task 4's undo route.
- The guide (shown when `GET /api/google` has no app), one card each, an Open button (new tab) to the exact page, a Done tick, a drawn hint of what to click, Copy buttons for values: (1) "Make your Google app" → `https://console.cloud.google.com/projectcreate`, name to copy `Roost`; (2) "Turn on Gmail" → `https://console.cloud.google.com/apis/library/gmail.googleapis.com` (Enable); (3) "Turn on Google Drive" → `https://console.cloud.google.com/apis/library/drive.googleapis.com`; (4) "Name it and add yourself" → `https://console.cloud.google.com/auth/branding` (app name `Roost`, your email twice; Audience: External); (5) "Make the two codes" → `https://console.cloud.google.com/auth/clients/create` (type **Desktop app**, name `Roost`), then paste both codes in the card's two fields; (6) "Let it last" → `https://console.cloud.google.com/auth/audience` (Publish app → Confirm), with the line "When you sign in, Google says it hasn't verified this app. That's expected: it's your own app. Choose Advanced, then Go to Roost." The first code's field checks `GOOGLE_CLIENT_ID_RE`'s shape live and says the 422 sentence.
- Add account (with an app): "Let Roost read and sort your Gmail" and "Let Roost save files to a Roost folder in your Google Drive", both ticked; a Name field filled after sign-in; Sign in with Google → `POST /api/google/connect` → `window.location.assign(url)`. An account row: name, address, Gmail · Drive chips, a calm dot with Connected / Sign in again / "Sign in again in 1 day", Rename, Which bots (main bot ticked; checkboxes), Disconnect (confirm in the sheet, never a browser dialog). On the phone width the sheet says "Add Google accounts on your Mac." instead of the Add button.

- [ ] **Step 1: Write the failing tests**: the guide shows six steps and gates Sign in on saved codes; a bad first code shows the plain sentence; `?google=failed&why=expired` opens the sheet with "That sign-in link was already used or is too old. Try Add account again."; an expired account shows Sign in again which calls connect with that account; no forbidden word ("OAuth", "scope", "token", "client secret", "API") appears in any rendered text; `mail_activity` renders "Archived 12 emails · Work" with Undo.
- [ ] **Step 2: Run** `cd web && npx vitest run tests/GoogleAccountsSheet.test.tsx tests/GoogleSetupGuide.test.tsx`; expected FAIL.
- [ ] **Step 3: Implement** with the `web/src/ui/` kit and `tokens.css` only; the sheet is a lazy chunk.
- [ ] **Step 4: Run** `cd web && npm test && npx tsc --noEmit && npm run size`, and the E2E `google.spec.ts` with `ROOST_GOOGLE=fake` (save codes → connect → back with Connected → Disconnect); expected PASS, size within budget.
- [ ] **Step 5: Commit** `feat(web): Google accounts with a step-by-step setup, Sign in again and mail Undo lines`.

### Task 8: The phone shows Google accounts (1.0.89)

**Files:**
- Create: `mobile/lib/google/google_accounts_screen.dart`, `mobile/lib/google/google_api.dart`
- Modify: the Settings screen (Connections: "Google accounts" row), the chat's note lines for `mail_activity` (text plus Undo through the same route), `mobile/pubspec.yaml` (1.0.89+90)
- Test: `mobile/test/google/google_accounts_screen_test.dart`, the note-line test

**Interfaces:**
- Consumes: `GET /api/google`, `PATCH /api/google/accounts/{id}` (Which bots), `DELETE` (Disconnect), the undo route.
- The phone lists accounts (name, address, state in words), Which bots and Disconnect; Add and Sign in again say "Do this on your Mac: Settings → Google accounts." (Google's return address only works on the Mac).

- [ ] **Step 1: Write the failing tests** for the list, the Mac line, Which bots, Disconnect's in-app confirm, and the `mail_activity` line with Undo.
- [ ] **Step 2: Run** `cd mobile && flutter test test/google`; expected FAIL.
- [ ] **Step 3: Implement** with the existing kit and `Tokens`.
- [ ] **Step 4: Run** `cd mobile && flutter test && flutter analyze`; expected PASS, clean.
- [ ] **Step 5: Commit** `feat(mobile): Google accounts in Settings and mail lines with Undo (1.0.89)`.

### Task 9: Docs, guide and the live check

**Files:**
- Modify: `CLAUDE.md` (Documentation Map entry for this plan), `docs/plans/2026-12-17-roost-files-and-google-design.md` (an "As built" note under Part 2), the user guide `roost_help` reads (`roost/help/`: a "Google accounts" section in plain words), `tests/test_docs.py` if it pins the map
- Test: `uv run pytest tests/test_docs.py -q`

- [ ] **Step 1:** Write the map entry, the as-built note (tables, tools, rulings above) and the guide section; run `tests/test_docs.py`; expected PASS.
- [ ] **Step 2:** Full suites: `uv run pytest -q`, `cd web && npm test`, `cd mobile && flutter test`; expected all pass.
- [ ] **Step 3: Commit** `docs: Google mail and Drive as built`.
- [ ] **Step 4 (with the owner):** `make rebuild` (disk guard first), `make mobile-publish`; the owner follows the guide on the Mac, adds an account, and asks the main bot "check my mail from today", "archive the newsletters", "reply to <x> saying …" (Send card or auto-checked), "save this PDF to my Google Drive in Lawyer". Verify: a lasting sign-in after publishing (look again after 8 days), Undo, " (2)" in Drive, gateway logs have no token.
