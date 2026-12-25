# Files to bots, Proton Drive, and Google mail and Drive: design (owner, 2026-12-17)

## Why

The owner lives in Proton (Mail, Drive, Pass) and trusts it most; Gmail holds several other accounts. Today:

- a lawyer sends PDFs to the owner's Proton Mail, and the owner wants them saved into the private folders of
  their Proton Drive without fuss;
- the phone can send a bot photos only, never a PDF or other file, and some work means reading many files (the
  owner mentioned "1000 to read");
- the owner's Gmail boxes are a mess, and a bot should be able to sort and clean them, and use Google Drive for
  some things.

The owner does not want a paid Proton plan, so Proton Mail Bridge (IMAP/SMTP for programs) is out. Proton stays the
home for private things; Gmail is connected through Google's own sign-in.

## Goals

1. **Files to bots.** From the phone (and the web), send a bot any file, PDFs first, also from other apps through
   Android's Share menu ("Share → Roost", e.g. from the Proton Mail app). A bot can read a PDF it was sent.
2. **Save into Proton Drive.** The owner shares their Proton Drive folder with a bot (Your Mac: folders). A bot
   can save a file it was sent into that folder (a new file, never over an existing one), read PDFs there, and find
   things. Proton's own Mac app encrypts and syncs it; Roost never talks to Proton.
3. **Google accounts.** Connect several Google accounts by Google sign-in. A bot can search, read, label, archive
   and mark mail; delete and send ask the owner; Drive: list, read (PDFs too) and save files; sharing asks.

## Non-goals

- No Proton Mail access by Roost (no Bridge, no unofficial clients such as hydroxide). For a quick "what did the
  lawyer write?" a bot may still read Proton's website in its own browser after the owner signs in there (works
  today, nothing built).
- No Proton Pass access. Roost's Vault keeps logins.
- No Google Sheets, Docs, Calendar, Slides or Contacts now; Gmail and Drive only.
- No bulk mail sending, no auto-replies, no mail moved between accounts.

## Anti-goals (would make it a failure even if it works)

- A Google token or the owner's mail text in a bot's computer, its workspace, a log, a URL, or a model prompt
  beyond what the bot reads in that run. (Owner decision 2026-10-22: keys never enter a bot's sandbox.)
- A bot sending mail, deleting mail or sharing a file with no card and no clear words from the owner.
- A bot quietly overwriting or deleting a file in the owner's Proton Drive.
- Opening any of `~/Library` to bots beyond the cloud-drive folders.

## Approaches considered

| | What | Trade-off | Chosen |
|---|---|---|---|
| A | Roost's own Gmail and Drive tools on Google's official API, Google sign-in (OAuth), token sealed in Roost | medium work; a few tools, each with its gate kind; Google's Python client (Apache-2.0) | **yes** |
| B | Google's `gws` CLI (or a community MCP such as taylorwilsdon/google_workspace_mcp) as the engine | covers every Google API, but hundreds of commands to sort into free and asks-you, a new program in the gateway, and a third party between Roost and the mail | no |
| C | Gmail over IMAP/SMTP with an app password | quickest, mail only (no Drive), labels clumsy | no |
| P1 | Proton: Share → Roost from the Proton app, save into the Proton Drive folder | no mailbox access at all; only files the owner picks | **yes** |
| P2 | Proton Mail Bridge | needs a paid plan, which the owner declined | no |
| P3 | hydroxide (unofficial bridge) | free, but unofficial and fragile on the account the owner trusts most | no |

## Part 1: files to bots and Proton Drive (built first)

**Sending a file.** The chat's + (phone and web) takes files besides pictures: PDF, plain text, Markdown, CSV,
Word (`.docx`), Excel (`.xlsx`) and images. A file is stored sealed like chat pictures (a new kind beside the
JPEGs, its name and type kept, its bytes `enc:v2`), at most 25 MB each and 10 per message. The message shows a file
chip (icon, name, size); tapping opens it. Android's Share menu lists Roost for these types; sharing opens a small
sheet (which bot, an optional line) and sends it as the owner's own message.

**Reading a file.** A bot gets `read_file_sent(file, page?, find?)` for a file sent in that chat: PDF text by
pages (the existing PDF reader's caps: pages per call, a time limit), text files, and the text of `.docx`/`.xlsx`.
Many files: it reads one at a time and keeps notes; a "1000 files" job is a Routine or a background job, not one
run (the builder decides the batching, within the existing run limits). **Taint (my call, after the builder
check):** sending a file is the owner's choice, but its text was written by someone else (a lawyer's PDF can carry
injected instructions), so reading any file's text taints the run like a Mac file or a web page. In the owner's own
chat that costs little (the owner-chat rules already let changes run after outside content); routines, handoffs and
rooms keep their rules. Files live in one per-user store (sealed bytes, name, type, source `you` · `mail` ·
`drive`, an optional thread and message); a mail attachment is a row with source `mail` and no message.

**Saving into a Mac folder.** `mac_save_file(folder, path, file)` writes a sent file into a granted Mac folder as a
new file (never overwrites; a taken name gets " (2)"), through the keeper's existing atomic create, with a
`mac_activity` line and Undo (which moves it to the Trash). It is a `write_create` like `mac_write_new`.
`mac_read` reads PDFs, `.docx` and `.xlsx` as text, by pages, besides text files.

**Proton Drive's folder.** The deny list opens exactly one thing in `~/Library`: a direct child of
`~/Library/CloudStorage/` (the folder macOS gives each cloud drive app, e.g. `ProtonDrive-<account>-folder`),
granted by the owner like any folder. Nothing else in `~/Library`. Any direct child counts (iCloud Drive, Dropbox or Google Drive for Desktop too, if the
owner grants them; my call). A one-time macOS permission click for the keeper is acceptable; the grant sheet says
what to click. Files Proton has not downloaded yet
(cloud-only) are listed; reading one may make macOS fetch it first; the builder checks that the keeper's first
access to the folder doesn't stall on a macOS permission prompt and, if it does, says what to click once.

## Part 2: Google mail and Drive (built second)

**Connecting.** Settings → Google accounts → Add account, done on the Mac's web app (Google sends the browser back
to `http://127.0.0.1:18800/...`, which only works on the Mac). The connectors plan's §8
(`docs/plans/2026-10-22-roost-connectors.md`) holds the flow: the owner's own Google Cloud app (a Desktop OAuth
client), `state` and PKCE, the refresh token sealed, the access token only in memory, Disconnect revokes. The
builder writes the click-by-click guide for the Google Cloud part and shows it in the Add account sheet.

**One sign-in per Google account (my call).** A Google account is one connector row holding the scopes the owner
ticked when adding it (Gmail, Drive or both); the Gmail and Drive cards each list the accounts that granted them;
Disconnect removes the account (both). **Several accounts.** Each account has its own sealed token and a short name the owner picks (Personal, Work…).
"Check my mail" means every account, each result marked with its account; "clean up Work" means that one. A reply
goes from the account the mail came to. Nothing is moved or copied between accounts by a bot.

**Scopes.** Gmail: `gmail.modify` (read, label, archive, trash) and `gmail.send`; Drive: `drive.file` only (the
owner's answer 2); plus `openid email`. These Gmail scopes are
"restricted": in Google's Testing mode the sign-in lasts 7 days. **To verify first:** whether an unverified app in
production status, used only by its owner, keeps a lasting sign-in with these scopes. If not, Roost shows "Sign in
to <account> again" weekly with one tap, and that is accepted.

**Tools and their gate kinds.**

| Tool | Does | Kind |
|---|---|---|
| `mail_search(account?, query, …)` | Gmail search syntax, newest first, short rows | read |
| `mail_read(id)` | one mail's text and attachment names | read (taints: mail is outside content) |
| `mail_attachment(id, part)` | an attachment becomes a sent-file the bot can read or save (Part 1) | read |
| `mail_label`, `mail_archive`, `mail_mark` | labels, archive, read/unread, many ids at once | write_change, runs in Just do it (Undo where Gmail allows) |
| `mail_trash(ids)` | to Gmail's Trash (30 days), never permanent delete | asks, with the list (one card for a batch) |
| `mail_draft(...)` / `mail_send(...)` | a draft; sending shows the Send card with From:, To:, Subject and the text | send always asks (or runs on the owner's clear words, as Send cards do today) |
| `drive_list`, `drive_read` | list and read (PDF and Office text) | read (taints) |
| `drive_save(file, folder?)` | save a sent file to Google Drive | write_create |
| `drive_share` | share a file | asks at the hard floor |

Unsubscribe is left out of the first build (my call): its link can point anywhere or send mail; a bot that is
asked can open the link in its own browser under the existing site rules. Label, archive and mark act on at most
`MAIL_IDS_PER_CALL_MAX` ids per call and `MAIL_CHANGES_PER_RUN_MAX` per run (builder picks the numbers); after the
run has read mail (tainted) they follow the owner-chat rule in the owner's own chat and the routine reviewer in a
routine, like other changes. When a Google sign-in has expired, a tool says so in plain words, the card shows Sign
in again, and a routine's Report says "Gmail <account> needs you to sign in again on your Mac" once, not every run.

Mail text is outside content: it taints the run like a web page, so an email can never tell a bot to send, delete
or share; the existing reviewer and cards rule those acts.

### As built (2026-12-18)

Part 2 is built (plan `docs/plans/2026-12-18-roost-google-mail-drive.md`). Facts and changes from the design:

- Schema v58: `google_apps` (one row per user: the client id and secret, sealed) and `google_accounts` (sealed name, email and refresh key, a keyed email hash, `scopes`, `bot_ids`, `state` ok or expired, `lasting`, `expired_told_at`). The access key lives only in memory (`AccessTokens`). `ROOST_GOOGLE=fake` gives a scripted Google for tests and the E2E.
- Tools as designed, with these rulings: `mail_search` and `drive_list` taint the run when they show rows (subjects, senders and file names are outside text); `mail_trash` always asks, and in a tainted routine, handoff or room run it is a kept skip with no model check; `mail_send` shows the Send card, and in your own chat the owner-chat reviewer may send only when every To and Cc address is in your own untainted messages in that chat or is the answered mail's From or Reply-To (memories and instructions never count, so a send to an address known only from memory shows the card); a tainted routine or chain send is a kept skip; `drive_save` writes into a "Roost" folder, a taken name becomes " (2)" up to " (50)", in your own chat only; `drive_share` always asks and is never reviewed.
- Label, archive and mark post a `mail_activity` line with Undo (`POST /api/mail-activity/{id}/undo`); Undo is the simple inverse, not the earlier state.
- A kept mail attachment's name is attacker-chosen, so it never reaches a clean run's prompt.
- A lapsed sign-in says one sentence for Gmail and Drive alike: "Google account <name> needs you to sign in again on your Mac (Settings → Google accounts)." A Report says it once.
- A new `mail` ask-first topic ("Email"); phone 1.0.89 lists accounts and mail lines with Undo, and sets an account's Which bots and Disconnect (adding an account and signing in again are Mac-only).
- Final review (2026-12-18): a kept Trash, Send or Share skip keeps its prepared card step (rows and the stored ids, bytes or file), and Do it runs exactly that (`roost/routine_review/skip_only.py`); the model's raw arguments never run, and these skips never offer Always (`may_allow` false). A save card for a mail attachment is titled in fixed words ("Save an email attachment to …"; the name only in its rows), so a card's answer line never replays the name. `mail_draft` is refused after outside content in a routine, handoff or room (`TAINTED_MAIL_DRAFT_TEXT`); in your own chat it follows the approval mode (`OWNER_CHAT_DRAFT_TOOLS`).
- Left open: the live check of whether the sign-in lasts past 7 days (step 4 with the owner); parallel Drive saves can create two Roost folders; the guide's Done ticks use one local key.
- Pre-existing, not from this work: `remember` stores tainted text as untainted in a tainted own-chat run (`roost/memory/tools.py`).

## Part 3: Connectors, one place for everything (owner, 2026-12-17: "make them connectors, we will have others
too", "one good spot, beautiful like Grok")

Google accounts are connectors (`connectors.kind = google`, the connectors plan's §8 schema), not a separate
Settings page. The existing Connectors screen (web: the Settings section, `web/src/components/connectors/`,
`settings/ConnectorsList.tsx`; phone: `/connectors`, `mobile/lib/connectors/`) becomes one gallery:

```
Connectors
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ ✉ Gmail       │ │ ▲ Google Drive│ │ ◆ Proton Drive│
│ 2 accounts    │ │ Personal      │ │ folder on Mac │
│ ● Connected   │ │ ● Connected   │ │ ● Shared      │
└──────────────┘ └──────────────┘ └──────────────┘
┌──────────────┐ ┌──────────────┐
│ 🔑 Any API     │ │ ＋ Request    │
│ 3 keys        │ │ a connector   │
└──────────────┘ └──────────────┘
```

- One card per kind, its logo-like mark in its own colour, the state in words (Connected · Sign in again ·
  Not connected) with a calm dot; tapping opens the card's sheet: its accounts or keys, Add account, Sign in again,
  Disconnect, what bots may do with it in one plain line, and Which bots (below).
- Proton Drive shows as a card too: it is a Mac folder grant of the CloudStorage folder (Part 1), shown here so
  everything that reaches outside lives in one place; its sheet says "Proton's app syncs it; Roost never talks to
  Proton."
- The API-key connectors (today's list) become the "Any API" card; nothing about them changes on the server.
- Later connectors (Search Console, Calendar, others) are new cards in the same gallery.
- The look follows `tokens.css` and the web/phone kits (dark only); the cards are the same on web and phone, two
  columns on a phone.
- **Which bots** may use a connector: every connector has the switch (the owner's answer 1 below).

## The owner's answers (2026-12-17)

1. **Which bots:** a mailbox (and every connector added from now on) is on for the main bot only; the owner switches
   other bots on in the card's sheet. Existing API-key connectors keep working for every bot (no change).
2. **Google Drive:** `drive.file` only: a "Roost" folder Roost makes in the owner's Drive, the files bots save there,
   and files the owner picks with Google's picker (the picker comes after the first build). Not the whole Drive.
3. **Weekly sign-in:** accepted if Google forces it for Gmail, as long as Roost says so kindly and early (below).

## Cozy (owner, 2026-12-17: "do cozy and don't make things harder for users")

Every screen here is for someone who is not technical. Binding for every task:

- **One button per step, Roost does the rest.** Adding a Google account is a guided sheet: each Google Cloud step
  is one card with a button that opens the exact Google page, the values to paste shown with a Copy button
  (Roost's address, the app name), a picture of what to click, and a "Done" tick; Roost checks each step it can
  (a pasted client id's shape) and says plainly what is wrong. Nobody types a URL or reads Google's docs.
- **Plain words only.** No "OAuth", "scope", "token", "IMAP" or "client secret" on screen: "Let Roost read and sort
  your Gmail", "Your Google app's two codes", "Sign in again".
- **Sensible defaults, nothing to configure.** Gmail and Drive are ticked; the main bot is on; the account's
  name is filled from its address (the owner may rename it).
- **Kind reminders, never surprises.** If Google will ask again in 7 days, Roost says so when connecting, shows
  "Sign in again in 2 days" on the card a day or two before, and one tap opens Google; a routine that meets an
  expired sign-in tells the owner once.
- **Files just work.** Share → Roost from any app, pick the bot, done. Saving into Proton Drive needs no folder
  typing: the bot names the folder in plain words ("Private / Lawyer") and the result line has Open and Undo.
- **Copy everywhere it helps:** the Copy button on code blocks (phone 1.0.87) is the pattern for any value a user
  has to move.

## Constraints (from CLAUDE.md, binding)

Listeners on 127.0.0.1 only; every user-content column `enc:v2` with `user_aad`; `user_id` in every query and 404
for another user's ids; licence allowlist (Google's API client is Apache-2.0; a `.docx`/`.xlsx` text reader must
pass the allowlist too, never PyMuPDF); tests never call Google or a real model; no secrets in code; files ≤800
lines; schema changes additive.

## Left to the builder

Table and column names, the exact caps, the file chip's look (following the existing picture chips), the Google
Cloud guide's wording, how a big batch of files is paced, and the order of tasks inside each part.

## As built (2026-12-17)

Part 1 (files to bots and Proton Drive) is built; Parts 2 and 3 are still design. Changes from the plan and spec:

- `mac_save_file` in your own 1:1 chat is judged by the approval mode after taint (like `OWNER_CHAT_RECORD_TOOLS`), because it writes only your own bytes and Undo is the net; routines, handoffs, rooms and helpers keep the tainted-write refusal.
- A picture never goes as a file: `POST /api/threads/{id}/files` refuses an image with "Send pictures with Add a picture.", and the phone routes images through the picture path.
- iCloud Drive lives in `~/Library/Mobile Documents`, which stays denied, so it cannot be shared; the Cozy line names only Proton Drive and Dropbox.
- A keeper timeout says "isn't downloaded yet" only under `Library/CloudStorage`; the CloudStorage exception accepts ASCII path parts only.
- A file's plain step words are fixed ("Read a file you sent"), never its name.
- `read_file_sent` is not in `WEB_RESULT_TOOLS`, so the local name finder may hide private names in its text; a sent file's name is quoted and escaped as outside content in every line the bot reads (prompt list, refusals, card title, Saved line).
- The result line has Undo only; there is no Open.
- The `mac` tool group's trigger words gained save, guarda, drive and proton.
- The web's old "Choose file" is now "Add a PDF to my documents", beside "Attach a file"; long file names end in an ellipsis.

Known limits:

- A pathological PDF page can hold one of the two parser threads until it finishes.
- A file sent in the middle of a run is readable from the next run (numbering is taken once per run).
- A save that finishes after the gateway's 60 s timeout has no Undo line.
- One unreadable file fails a chat File pick on the phone.
- Loose uploads (never attached to a message) are not swept; the limit is 20 per thread per 10 minutes.
- The kinds lists live in five places (server, web, phone Dart, Kotlin channel, extractor) and must change together.
- `.markdown` is accepted by the server only, not offered by the pickers.
- `os.link` inside File Provider folders (the no-overwrite save) falls back to a link-refusing path; its behaviour in Proton Drive is for the live check.
