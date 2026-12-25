# Permissions in plain words (owner, 2026-11-14/15)

The checkup found permissions shown three ways: the composer pill (Ask me · Just browse · Full auto),
Settings → Browsing actions (the same three again) beside Approval mode (Ask every time · Auto-edit ·
Review first) and ten "Always ask about" switches, plus a "Hard floor" badge and three names for content
from the web. "Ask me" and "Ask every time" sound alike but govern different things, and "Full auto"
sounds like it pays and sends on its own, which it never does. The owner agreed to "one clear permission
model" (2026-11-15) and skipped the questions.

## The rule of this round (the orchestrator's call)

**Nothing a bot may do changes.** Every wire value, gate rule, mode and topic stays exactly as it is
(`ask` / `auto_edit` / `plan`, the `browsing` topic, `auto_review`, the hard floor, the topics). Only the
words, the grouping on screen and the card verbs change, the same on the web, the phone and in the
server's own lines.

## One Permissions card, three plain questions

The bot's Settings card is titled **Permissions** (was "Approval mode") and reads top to bottom:

1. **Changing your things** (tasks, money, notes, documents, files, projects, memory, team, routines,
   programs) — the approval mode:
   | wire | label | line under it |
   |---|---|---|
   | `ask` | **Ask me first** | Every change waits for your OK on a card. |
   | `auto_edit` | **Just do it** | Ordinary changes happen at once, each with Undo. Risky ones still ask. |
   | `plan` | **Show me a plan** | It lists its changes on one card first. Accept runs them all. |
2. **On websites** (Linux computer bots only) — the chat mode, same three as the composer's pill:
   | chat mode | label | line under it |
   |---|---|---|
   | `ask` | **Ask me first** | Every click on its computer waits for your OK. |
   | `browse` | **Click freely** | Ordinary clicks just happen. Buttons it can't read still ask. |
   | `auto` | **Click and check** | It also asks its own model about buttons it can't read, instead of you. |
3. **Always asks** — one fixed line, no switch, always shown:
   "Paying, sending, posting, deleting and account changes always wait for your OK, whatever you pick
   above." (Replaces the locked "Posting and sending · always asks" switch.)

Under them, a fold **Also ask first about** holds the topic switches (same ten topics, same labels).

The composer's pill shows the same three website labels (Ask me first · Click freely · Click and
check); its title stays "Chat mode" only where a screen reader needs a name, otherwise "On websites".

## Cards

- Ask cards: **Allow** / **Don't allow** (were Yes / No); **Allow for this session** (was "Yes for this
  session"). The server's result lines say the same: "Allowed: {title}", "Allowed for this session:
  {title}", "Not allowed: {title}" where they said Yes/No before.
- The **Open** card keeps **Open** / **Don't open**.
- The Send card (Send · Don't send · Change it…), Proposal card (Accept · Edit · Decline), Pay card and
  every other card keep their verbs: they already say what happens.
- The "Hard floor" badge becomes **Always asks**.
- Content from outside: one name everywhere a person reads it, **From a web page** (was "Based on outside
  content", "from web content" and the "Web" mark). The model-facing wording in prompts may stay.

## Where

- Web: `web/src/components/approvals/constants.ts`, `web/src/components/profile/ApprovalModeCard.tsx`,
  `web/src/lib/chatMode.ts`, the chat mode pill, the Ask card and the marks.
- Phone: `mobile/lib/profile/approval_card.dart`, `mobile/lib/chat/chat_mode.dart`,
  `mobile/lib/features/chat/composer.dart`, `mobile/lib/chat/cards/approval_cards.dart`.
- Server: `roost/approvals/texts.py` (`MODE_LABELS`, the result lines, `OUTSIDE_CONTENT_MARK`) and any
  other line a person reads that names these.
- CLAUDE.md's vocabulary table gets the new words (the orchestrator does that).
