# Roost user guide

More detail on what bots do and what always asks. The overview is in the [README](../README.md).

## What bots can do

- **Quick, honest replies.** Every reply opens with a short "On it" line in
  words, the chat never blocks (a message to a busy bot says "Queued, I'll
  pick it up next"), and a Stuck bot says why and what to do ("Take control to
  clear it"). Hover a message to add a tapback; times are labelled Madrid.
- **Links, replies and reactions.** Tap a link in a bot's message on the
  phone: a sheet shows the site and the whole address, with **Open** (a
  browser tab over Roost, and Back returns to the chat) and **Copy link**; on
  the web, hover a link to see its whole address. Under each bot reply on the phone sit its time, **Copy**,
  **Reply**, **React** and the speaker. Slide any message to the right to
  reply to it. A reaction pops in as a small pill; tap it to change or clear
  it.
- **Options cards and Decisions.** When a bot needs a choice it shows two to
  four options with the safe one marked, or you type your own; Dismiss counts
  as No. What you picked is listed under Decisions on its Info tab, with
  Forget so it may ask again.
- **Routines and Reports.** A routine is a name, instructions and Madrid times
  on a bot's Info tab. It runs while you are away, in its own run log, and its
  result arrives in the chat as a Report. A bot makes one when you ask for it or
  agree to it; one it thinks of itself starts only when you press Approve.
  Reminders, an end-of-day summary and
  budget alerts arrive as Reports too.
- **The question book.** A bot unsure about something that is not urgent picks
  a safe default, notes the question under Questions on Info, and carries on.
  Your answer comes back as your own message.
- **The Plan.** Each bot keeps a Plan (Calendar, Kanban or plain text) of what
  it means to do, and you can edit it. "Use the full limit until it resets"
  stays off until Roost can read your usage limit.
- **Approval modes.** Each bot is in one mode: *Ask every time*, *Auto-edit*
  or *Review first*. A hard floor (secrets, mass edits) asks in every mode.
- **Ask and Proposal cards.** A bot that needs your OK stops on an Ask card
  (Yes or No). In *Review first* it collects its changes into one Proposal
  card (Accept, Edit or Decline). Yes or Accept runs exactly what the card
  showed.
- **Files from links.** Ask a bot to download a file and it sends it to you
  in the chat. In your own chat it does so when your words clearly ask for
  that file; otherwise it asks first. It can also attach a file from the chat
  to a website, asking first unless you clearly told it to. Your OK covers
  only that one file on that site; another file, or another site, asks
  again, and an OK for your photos never covers a file.
- **Files a bot makes.** Ask for a PDF or another file and the bot sends it to
  you in the chat (up to 2 MB). "Make a PDF and send it to him" works too: the
  bot makes the file, puts it in the chat, then attaches it on the site.
  Bots make PDF, Word and Excel files in their own workspace, with no
  internet needed, in Western, Georgian, Russian and Greek letters. The
  Board's own PDF maker has only Western letters.
- **Mac folders.** You grant a folder on a bot's Info tab. The bot can find,
  read, create, edit, rename and trash files there; every change shows a
  diff and has Undo.
- **Your bots' computers.** Each bot can work on its own Linux computer
  (a sealed container on this Mac with a browser). Switch a bot between
  "Linux computer" and "Mac Brave" on its Info tab; a bot starts on its Linux computer.
  Open its Computer tab to watch the live screen, or "Computer is asleep"
  when it is resting. **Take control** fills the window with the bot's screen:
  your clicks, keys, scrolling and paste go to it while you hold control,
  and the bar reads "You're in control · I'm done". **I'm done** asks "Which account did you
  use?" (optional); your answer is saved as a label next to the site under
  "Vault: site logins" on the Computer tab, with Forget on each, and the bot
  is told. Roost never stores the password you type. Bot computers are not
  encrypted beyond your Mac's disk yet.

## Your bot uses its computer

A bot on its own Linux computer can use the browser there like you would:
it looks at the page, then clicks, types, presses a key or scrolls, one
step at a time, and looks again to check what happened. Its chat shows each
step ("Clicked 'Search'", "Typed into 'Search' (8 characters)", "Pressed
Enter"), and the live screen on its Computer tab shows a ring where it
clicks.

- **What just happens.** Ordinary browsing (opening menus and tabs,
  following links on the sites you named, typing your own words into a
  search box) is a *Browsing action*. Browsing actions are set to
  **Just do it** by default. Pick **Ask first** under "Browsing actions" on
  the bot's Info tab to have every click wait for your OK.
- **What asks.** In your own chat the bot does what you asked: it may send,
  submit, accept, delete or change an account without a card. Paying still
  asks, unless you told it to buy and the price is within your spend limit. A
  button the bot can't read, or an email address or phone number you never
  gave, goes to a check against your own words or stops on a card. In a
  routine, sending and submitting are checked against its instructions, and
  paying, deleting and account changes ask. A card shows a picture of the
  button, its words, the site and what the bot expected. Allow checks the page
  again and clicks only that same button.
- **Voice messages.** A bot can listen to a voice message on a page, such as
  WhatsApp's, and read its words. Your Mac writes the words down; the sound
  is not kept and never goes to a cloud. The sender may see the message as
  played. Up to 5 minutes of a message are heard. Georgian needs a one-time
  3 GB download on the Mac (`make voice-georgian`), and Georgian numbers and
  dates are often misheard, so the bot checks them with the person. Bots
  can't answer calls.
- **New sites ask.** The bot stays on the sites you named in the chat. A link
  to any other site asks first; Yes adds that site for this chat.
- **Signing in.** The bot signs in itself and types the email you gave it.
  When the page asks for a password or a code, the chat shows a card with a
  masked box: type it there and Roost puts it straight into the page (the
  bot never sees it). Tick **Save in Vault** to keep a password for next
  time. Only a passkey, a security key or a QR code needs **Take control**.
- **What it never does.** It never types into a password box, never uploads
  a file, never acts outside its browser's page, and never clicks while you
  hold its computer. What it typed is never logged or kept, and its
  screenshots are never stored.
- **When it can't.** If it misses the same button twice, or runs out of
  steps, it goes Stuck with the reason and what to do next, and a hand shows
  in its eye. **Take control**, do the step yourself, then **I'm done**: the
  bot looks at the screen again before it touches anything. Under "Which
  account did you use?" there is a longer box, **What should the bot know?**
  (up to 4,000 characters), for what went wrong and what to do next. It
  reaches the bot as your own message and answers an open Stuck card, the
  same as typing in the chat. It is never saved in Vault.
- **Money and site credits.** Roost tells paying from sending by what the
  page shows, not by one word:
  - Card boxes, a payment widget (Stripe, PayPal, Klarna, Google Pay and
    others) and paying words (pay, buy, checkout, order, subscribe, upgrade,
    renew, bid, send money) always ask you, with no model.
  - A site's own credits are not money: sending an Upwork proposal "for 12
    Connects" is a send, and its card shows "Costs: 12 Connects". More than
    30 credits in one click always asks. "Buy Connects" is paying.
  - A send, submit or accept with a € or $ price on the button or in its pop-up
    ("Hire for $400", "Confirm · Total €36") goes to the checker on the bot's
    own model with the amount: it runs only when your words clearly cover that
    amount, and otherwise the card asks. With the checker off, the card asks.
  - A Bid box or a Boost switch on a form is ordinary browsing; what sends the
    form is judged on the Send button.
- **Times.** Every message, Report and card in the chat shows the time it was
  sent, on the web and on the phone.

## Notes and documents

Your notes and documents (docs, sheets and PDFs) belong to you, like your tasks and money, and every bot works on the
same ones: ask a bot to "save all my tasks in a document" or "make a sheet of my October expenses".

- **Notes** are markdown with tags (`#tag` or a `tags:` front matter) and `[[links]]` to other notes. Search
  ignores case and accents. On the Board's Notes tab you search, edit with a preview and follow links.
- **Documents**: docs and sheets open in the built-in editor (Univer, only its open-source parts); PDFs open in a
  viewer. A PDF you upload counts as outside content until you press **Keep**.
- Two places editing the same note or document never overwrite each other silently: the later save is told it
  changed, and you pick **Load the latest** or **Keep mine**.
- Everything is encrypted at rest with your key: one encrypted blob per document.

## Agree on a job once

Tell a bot what you want done from now on, for any kind of work: "answer
whoever writes about the flat, but ask me before a price". When you agree, the
bot writes it down as a routine and says in one sentence what it will do by
itself. Later runs follow that and don't ask you again. You can read, change,
pause or delete it with the bot's other routines.

If the chat has read a web page or someone's message, Roost first checks that
the job is really what you two agreed. If it isn't sure, you get a card and
your Approve saves it. Paying by card, passwords, deleting and account changes
still ask.

## Routines that check themselves

A routine you wrote is your OK for the job it describes. When a routine has
read a web page and then wants to change your records (tick, change or
delete a task or its steps, change or delete an expense, set a budget, edit a
note or a document, change a project), the bot's own model checks the change
against the routine's instructions first. Adding something new, such as a task
or an expense, isn't part of this check: a routine already adds those within
its usual limit. If it fits, it runs and is marked
"(auto-checked)". If it doesn't, nothing changes: the bot skips it, carries on,
and its Report lists what it skipped.

- **Do it** runs exactly that change, once.
- **Always for this routine** runs it and remembers your OK for that kind of
  change on that routine ("Allowed by you: delete a task"), so you are not
  asked again. The check still runs every time.
- **Dismiss** drops it.

Skipped changes also wait in My turn on Home, under Recently blocked, marked "From a web page",
because the bot wrote them after reading one. The routine's editor lists
what you allowed, with **Remove** on each. A bot set to "Ask me first"
keeps asking you with a card, as before.

The same check now covers clicks. When a routine wants to send, post,
submit or accept something on a site, the bot's own model checks the click
against the routine's instructions. If it fits, the click runs. If not, the
bot skips it, and **Do it** later runs it again only if the page still shows
the same button and text. Paying always asks you. So do passwords, files,
deleting things and changing an account.

If the checker cannot see the whole request, because it is too long, it
does not guess. It skips.

If a routine is skipped three times in a row, the run stops, and its Report
tells you. If one routine is skipped more than 20 times in a day, the check
is off for it until midnight, and the routine asks as before.

## When you asked for it in your chat

In your own chat, your words count. If you ask a bot to install an app,
connect Claude Code, or run Claude Code after it read a web page, the bot's
own model checks that step against what you wrote. If it fits, it runs and is marked "(auto-checked)". If not, you get
the same Ask card as before.

- **Messages to people.** "Answer him", "text her what the letter says" or
  "send it" is enough: the bot writes the message and sends it with no card.
  You still get a Send card when you didn't ask it to write to anyone, when the
  text makes up something about your work, prices, dates or promises, or when
  it would give away your private details.
- At most 3 steps are checked in one run, and never the same step twice.
- Paying, changing a service with a key, signing out of Claude Code,
  passwords, and a card number never go to the checker. They always ask you.
- "Ask me first" and "Show me a plan" keep every card.
- When one bot asks another bot, or a room works, your words from the start
  of that work count. A routine's instructions count when a routine started
  it. A bot you @mention gets no check: it asks as before.

## Recently blocked

On Home, under My turn, **Recently blocked** lists everything the checker
skipped: from routines, from bots helping each other, and from rooms. Each
row has **Do it** and **Dismiss**. Routine rows also have **Always for this
routine**, except moving mail to the Trash, sending mail and sharing a Drive
file, which always wait for you. The phone shows the same list, the same buttons, and the list of
what you allowed.

## Claude Code in a bot's workspace

Any bot can use Claude Code, Anthropic's coding assistant, inside its own
workspace, to write and fix code for you. It works only in that bot's
workspace, never on your Mac.

- **Connect it.** Ask the bot to connect Claude Code. It asks first (an Ask
  card, every time); Allow installs it in the bot's workspace.
  Connecting restarts the bot's workspace, so any background jobs it has
  running there stop.
- **Sign in yourself.** In the Mac's Terminal, in the Roost folder, run
  `make technician-login BOT=<the bot's id>` and follow the steps with your
  own Claude account. `make technician-status BOT=<the bot's id>` says only
  whether it is installed and whether you are signed in.
- **What the bot does.** Give it a coding job in the chat. The bot hands the
  job to Claude Code, which edits and runs things in the workspace in the
  background, and the chat tells you in plain words what changed and what it
  ran. If the bot read anything from outside first (a web page, a file, a
  search), it asks first with an Ask card, even in your own chat; Allow
  starts the job.
- **Sign out.** Ask the bot to sign Claude Code out (it asks first). This
  removes the login from the workspace and restarts it, so background jobs
  running there stop. Retiring the bot removes it too.
- **Your login stays yours.** Roost never sees your sign-in. It lives only in
  that bot's workspace, in a folder the bot's own commands and programs cannot
  read. Claude Code itself can read it (it needs it to work), so the folder's
  own rules forbid it to open the login, and hooks or git hooks in the bot's
  project files are switched off, so the bot cannot make Claude Code run its
  code. Keys and tokens are hidden from the chat and the logs.

## Private names

Roost hides what you tell it to before anything goes to the AI.

- **Names you list are hidden.** In Settings, Privacy, Private names, add the
  people and businesses you want hidden, with any nicknames or other
  spellings. Each one is replaced by a placeholder such as `⟦person 1⟧` or
  `⟦business 2⟧` on every model call: chat, helpers, memory capture and
  summaries, the checks that review a bot's actions, voice correction, notes,
  documents, files read from your Mac, web pages and the bot's own
  instructions. Capital
  letters and accents do not matter ("María" and "maria" are the same), and
  "Ana" is never hidden inside "Banana". The same person keeps the same
  placeholder through a whole chat, and after a restart.
- **Names you did not list are suggested, never hidden by guesswork.** An
  optional small model that runs on your Mac (about 197 MB, downloaded only
  after you switch it on) looks for people's names in your own text (your
  messages, memories, records and files). Roost looks for people's names in
  what you write and suggests them here. Nothing is hidden until you tap Hide.
  Settings, Privacy, Private names shows them under Found in your chats, with
  how many times each was seen. Hide asks "Who is this?" (optional, up to 40
  characters, like "my lawyer"): the bot sees that note next to the hidden
  name. Don't hide drops the suggestion. A name can also carry a note when
  you add or edit it. Street addresses are still hidden on their own. It
  never runs on web pages: names there are public.
- **You always see the real value.** The bot writes the placeholder and Roost
  puts the real name back in what you read, and in the tasks, notes and
  messages the bot writes for you.
- **What was hidden.** In a chat, the three dots menu has What was hidden: the
  placeholders used in that chat with their real values, and a button to add a
  missed name to your list (Always hide). Hide a name… in the same menu adds
  a name to your list from the chat.
- **A search with a private name asks first.** If a bot is about to search the
  web or open a page with a private name in it, Roost shows an Ask card first
  (Allow or Don't allow), because the name would leave your Mac. In a routine,
  a handoff or a room the routine reviewer decides instead, and otherwise the
  search is refused.
- **Bots know.** Every bot is told what the placeholders mean and can read
  this guide.
- **Not covered.** Pictures and screenshots, and Claude Code in a bot's
  workspace, which talks to Anthropic itself.

## Google accounts

Bots can read and tidy your Gmail and keep files in your Google Drive. It
is set up once, on your Mac, and it is yours alone.

- **Set up.** On your Mac open Settings → Google accounts → Add account. The
  sheet walks you through making your own small Google app (a few clicks in
  your Google account) and pasting its two codes into Roost. The last step
  adds your Gmail addresses as test users, every address you'll connect.
  Then sign in to
  each Gmail or Drive account you want. Give each a short name such as
  Personal or Work, and choose which bots may use it. Adding an account only
  works on the Mac, because Google sends you back to it.
- **What bots can do.** Search and read mail, sort it (label, archive, mark
  read), write drafts, reply, save a file you sent them to a Roost folder in
  Drive, and read files there. "Check my mail" looks at every account; "clean
  up Work" means just that one. Mail text counts as from outside, so an
  email can never tell a bot what to do.
- **Undo.** Sorting mail leaves a line in the chat with Undo.
- **What always asks.** Moving mail to the Trash and sharing a Drive file
  always ask you first. Sending asks too (a Send card), unless you plainly
  told the bot in your own chat to write to that address. A routine, or a
  bot helping another, that read outside content never trashes, sends or
  shares by itself: it sets it aside in Recently blocked, where **Do it**
  runs exactly what the row shows (these rows have no Always). After
  reading outside content, only your own chat writes drafts.
- **Sign in again.** Google asks each account to sign in again once a week. Then a bot says
  "Google account <name> needs you to sign in again on your Mac (Settings →
  Google accounts)." Tap Sign in again there; nothing is lost.
- **Disconnect.** Disconnect on an account removes it from Roost and tells
  Google to forget it. You can also turn email questions to Ask first in a
  bot's Permissions.
- **Your phone** shows your accounts and the mail lines with Undo; there you can choose which bots use an account or disconnect it, but adding or signing in again is on the Mac.

## Safety notes

- **Localhost only.** Every listener (gateway, keeper, egress proxy)
  binds `127.0.0.1` and refuses to start on anything else
  (`roost/config.py::load_config`). The one exception is the gateway
  inside its Docker container, which must bind `0.0.0.0` there — allowed
  only with `ROOST_IN_CONTAINER=1`, and compose publishes it on the
  Mac's `127.0.0.1:18800` alone (pinned by `tests/test_compose.py`). Nothing here is reachable from
  another machine, except your phone over your own Tailscale network
  (`tailscale serve`, tailnet only).
- **Bots act only through gated tools.** A bot's model gets web tools
  (`open_page`, `read_page`), your records, and Mac folder tools you
  grant. On its own Linux computer it can also click and type (see "Your
  bot uses its computer"); buying, sending and submitting there always ask.
  Programs it writes run only in its own sealed workspace (below). Every tool
  call is gated and audited (`roost/talk/gate.py`), and a page's text
  always reaches the model wrapped as untrusted data, never as
  instructions.
- **Workspace containers are sealed.** A bot's programs (`run_program`) run in
  its own Docker container with no network by default (a per-bot "Internet in
  the workspace" switch turns it on; `roost/keeper/workspaces.py`), a read-only
  root filesystem, dropped capabilities, and resource limits. Your keys never
  enter it.
- **A bot's browser is egress-filtered.** Each bot's browser routes every
  request through a proxy that blocks loopback, private, link-local and
  carrier-NAT addresses and every port Roost or its predecessor binds
  (`roost/keeper/proxy.py`, `roost/desk/url_policy.py`) — a hostile page
  can't pivot a bot's browser into your home network.

