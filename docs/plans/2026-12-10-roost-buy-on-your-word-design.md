# Buy on your word — design (owner, 2026-12-10)

## Intent

"Make it more free, like Grok or Claude Code." In your own chat your message is the permission: "buy 80 Connects",
"accept the terms", "bid $25" and the bot just does it. Where a check is still really needed it comes once, up front,
as a plan you approve, the way an approved routine then runs freely. Only something unusual (more money than your
limit, another site, a step your message never asked for) stops the bot and asks.

## What stops the bot today (audit, 2026-11-25 → 2026-12-09, your chat, WhatsApp bug left out)

- A click on a button Roost can't read (`unknown`: Save contact, Save, Add portfolio, Upload images, Done) asked 10
  times. Every bot has auto-review on; the reviewer refused or the control was not "plain", and Roost logs neither.
- Typing a bid amount into Upwork's "Bid" box asked 6 times (`type`, `hard_floor`).
- Buying asked twice for one purchase (Select the amount to buy, then Buy Connects; the first was fixed 2026-12-07).
  A spend never runs on your words today (W3, 2026-11-03: `OWNER_WORDS_CLASSES` has no `spend`;
  `OWNER_CHAT_STILL_ASKS = {spend, unknown}`).
- Of 30 Ask cards in chats, 12 ended `failed`.

## Goals

1. **Buying on your word, up to your limit.** In your own chat, a spend click (or Enter on a buy form) runs with no
   card when all hold: your newest own messages ask for this purchase (the owner-words check on the bot's own model,
   as W2, now allowed `spend`); the amount Roost reads from the page (`PageTarget.money`, currency amounts only) is at
   or under your **spend limit**; the site is in the run's fence (your own chat widens it as today).
2. **One plan card above the limit.** A spend over the limit (or one your words cover but whose amount Roost can't
   read) parks on one **Purchase card**: "Buy on upwork.com · up to $120 · Allow / Don't allow". Your Allow is a
   **purchase allowance** for the rest of the run and the run that continues: spend clicks on that site up to that
   amount (in total, see §Decisions) run with no further card. Carried like `ApprovalState.upload_hosts`.
3. **Buttons Roost can't read.** In your own chat an `unknown` click goes to the reviewer on the bot's own model
   judged against your newest messages, whatever the bot's auto-review switch says, unless the bot is set to ask
   (Ask me first, Show me a plan, or the On websites pill on Ask me first). A refusal is logged with the reviewer's
   one-line reason, and the card says it ("I wasn't sure this button is what you asked for").
4. **Typing what you asked.** In your own chat, typing a number into a price, bid, amount or quantity box runs (a
   number is never read as a phone number or a secret there); typing your own words already runs.
5. **The limit.** One number per account: **€50 per purchase** by default, set in Settings → Permissions (web and
   phone), 0 means "always ask". Shown on the Permissions card as "Buys up to €50 on your word".

## Non-goals

- Routines, handoffs and rooms: unchanged (a routine's standing permissions already cover approved acts; paying in
  an unattended run keeps its card).
- Card forms: the Pay card stays (the security code is never stored). Only a card the site already keeps (Upwork,
  Amazon one-click) can run with no card.
- Password and email changes, password boxes, Vault passwords, certificates: unchanged.
- Why 12 Ask cards failed: a separate look after this (noted in §Left to the builder).

## Anti-goals

- A bot that spends because a **web page** told it to. Spending on your word needs your words; a run tainted by web
  content still needs your newest own messages to ask for the purchase (the check reads only those).
- A limit that can be talked around: the amount and site are checked by fixed rules, never by a model.
- Silent spending: every purchase that ran posts a chat line "Bought on upwork.com · $12 · on your word" (or "· you
  allowed up to $120") with the amount Roost read.

## Approaches

1. **Smarter checker only**: every risky step to the reviewer, the limit in its prompt. Cheapest; the limit is soft.
2. **A plan for every job**: the bot writes a plan (site, steps, max spend) before risky work; fixed rules check each
   step. Most predictable, most work, and small jobs pay for plans they don't need.
3. **Mix (picked, owner 2026-12-10)**: money by fixed rules (site + read amount ≤ limit, or one Purchase card),
   everything else (unreadable buttons, typing, accepting terms) by the reviewer on your words.

## Decisions

- Owner: approach 3; option A (your words up to a limit; one plan card above); the bot should feel "like Grok".
- My call: the limit is **per purchase** (each spend click), and a Purchase card's allowance is the card's amount
  **in total** for its site for that run and the run that continues (two $60 buys under a "$120" card run; a third
  asks).
- My call: other currencies compare by number with no conversion (€50 covers $50 and £50). Simple, close enough.
- My call: amounts Roost can't read count as over the limit (the Purchase card asks once, with "amount not shown").
- My call: a credits button ("Send for 12 Connects") is unchanged (credits are not money, M1).
- My call (builder check 1): the Purchase card shows the amount Roost read and an editable **Up to** field,
  prefilled with that amount. Allow runs the parked click (as every Ask card's Yes runs its stored call) and the
  allowance carries `Up to` minus that click's amount: the host and the **remaining amount**, not just the host
  (an extension of the `upload_hosts` pattern). The server checks Up to ≥ the read amount and ≤ 100× the limit.
- My call (2): **what counts as a purchase** for the limit: a `spend` click or key, any act whose page money is
  `card`, and an `unknown` button beside a currency amount. A send, submit or accept beside a currency amount
  (a bid, a proposal, an offer: money you earn or quote) is **not** a purchase: it keeps the reviewer on your words,
  told the amount (M2), with no fixed limit and no Purchase card.
- My call (3): when the amount can't be read, Allow covers **only that one click**: no allowance is carried.
- My call (4): the amount compared to the limit is the control's own label amount when it has one, else the
  **largest** amount in its dialog or form.
- My call (5): Ask me first and Show me a plan keep every card (Goals 1–4), as the reviewer work of 2026-11-25 does;
  the On websites pill on Ask me first does too. Within a carried allowance, later spends on that site need no owner-
  words check: only the site and the remaining amount (your Allow was the consent).
- My call (6): typing a number into a price, bid, amount or quantity box runs with no source check: typing commits
  nothing, and the click that sends it is judged with the amount (a purchase by the limit; a bid by the reviewer on
  your words).

## Left to the builder

- Schema v56 for the limit (account-level, plaintext number and currency code), its route and the Settings rows.
- Where the purchase allowance lives in `ApprovalState` and how it is carried (follow `upload_hosts.py`).
- The Purchase card's kind and wire (reuse the Ask card with a `purchase` block if that is simpler than a new kind).
- The reviewer's refusal reason in the audit (`detail.why`, capped, sealed as the audit already is).
- A short look at the 12 failed cards, reported, not fixed in this work.
- Tests: the gate rules (pure), the Purchase card's carry-over, the limit route, web and phone Settings; an E2E on the
  fake shop ("buy the mug" under the limit runs; over it shows the Purchase card; Allow buys).

## After the final review (2026-12-11)

These override the sections above where they differ.

- **Enter.** For a key the target is the text box, so the amount is the largest of the button Enter submits and the
  amounts around it: a box labelled "Amount (min €5)" never hides "Buy now €500".
- **One purchase on your word per run.** Once a purchase went out on your word, later ones in that run need a
  Purchase card's allowance or park on the Purchase card (`ApprovalState.bought_on_word`). One "buy" message buys
  once; the cost if this is wrong is one extra card on a job that buys several things.
- **Buttons Roost can't read.** Such a button is a purchase only with a currency amount on its own label. One that
  only stands beside an amount (a "Save" in a dialog that shows "$25/hr") keeps the reviewer or its card. This
  narrows Decision 2.
- **Card money never goes to a reviewer.** A button Roost can't read beside card boxes or a payment frame keeps
  its hard-floor card, in your chat and in Full auto.
- **Permissions wording.** Always asks: "Paying by card, password and email changes, and anything in routines or
  from other bots always wait for your OK, whatever you pick above." The buying line, only for a bot in Just do it
  on its Linux computer with On websites off Ask me first and a limit above 0: "In your chat, a purchase you ask
  for runs if it costs up to €50; above that it asks once." Otherwise: "Always asks before buying." This replaces
  Goal 5's "Buys up to €50 on your word".
- **Up to.** The card offers it only where its Allow can leave an allowance (`purchase.carries`): never on a
  routine skip's card or a card in a routine's run log. A live `approval_card` frame does not know the routine, so
  a routine's card says so once it is read from `GET /api/approvals` or `/api/approvals/{id}`.
- **A refused words check** gives the Purchase card the line "I wasn't sure this button is what you asked for."
