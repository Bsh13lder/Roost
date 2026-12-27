# Agreed jobs: agree once in the chat, then the bot works

Owner, 2026-12-25: "the bot need be generic, if [someone] will ask for any task, and like you, we agree about something
and you work". No list of names, no job types: any work, for any bot.

## What was missing

- A bot promised in the chat ("I'll answer them from now on") and forgot it: a later run reads its routine's
  instructions, not the chat, and is judged by those instructions alone.
- After the chat had read a page, `create_routine` and `update_routine` ran with no check. The instructions are the
  bot's permission later, so a page or someone's message could have put words there.

## Approaches

1. **A list of people or jobs a bot may handle alone.** Simple to check, but the owner refused it: not generic.
2. **A new "agreement" record with its own store, cards and screens.** Clear, but it repeats what a routine already is
   (instructions, a schedule or a page watch, a log, pause, delete).
3. **The routine is the agreement (chosen).** The bot writes what was agreed into a routine; the owner sees, changes,
   pauses or deletes it where routines already are; nothing changes in the database.

## What is built

- **A1 The bot writes it down.** `AGREED_WORK_TEXT` (`roost/talk/instructions.py`, every bot): an agreed job that goes
  on after the reply is a request for a routine; change the one that already does it, else create one; write who, where,
  what runs without asking and what asks first; say it in one sentence; never make up facts about the owner. A routine's
  run is told its instructions are what was agreed, so it doesn't ask for the same thing again.
- **A2 The agreed check** (`roost/agreed/`, verdict reasons `agreed_work` and `agreed_unsure`). In the owner's own chat
  after outside content, instructions given to `create_routine` or `update_routine` go to the bot's own model with the
  newest chat lines from both sides (a short "yeap" agrees to the bot's line just before it, and to no more), the new
  instructions whole, and the saved ones for a change. Only an exact `fits` saves them, marked "(auto-checked)".
  Anything else, an error included, saves nothing, and the bot uses `propose_routine` or `propose_routine_change`, where
  the owner's Approve saves it. A clean chat is not checked, a change of time only is not checked, and Ask me first and
  Show me a plan keep their cards.
- **A3 A kind of person counts.** The routine act reviewer is told that "whoever writes about the flat" covers each of
  them.

## Not changed

Card payments, passwords, deleting and account changes still ask. Routines, handoffs and rooms still cannot write
routines. A watched page must still be one the owner named.

## Known limit

A routine's act reviewer checks that a message fits the agreed job. It does not check the facts in it: there the bot has
only its instruction never to make up facts, prices, dates or promises about the owner.
