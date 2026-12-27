# Hearing voice messages (2026-12-26)

The owner asked why bots can't hear a voice message sent on WhatsApp. A bot could press play, but its computer has no
sound, so it got no words. Built 2026-12-26.

## What it does

- `hear_voice(index, language?)`, a read tool of the computer group: `index` is a voice message's play button from the
  newest look. Only a plain play button is pressed (`is_play_button`), and the voice service is asked first whether it
  is there, so nothing is marked as played for no reason.
- `roost/desk/page_sound.py` presses the button in the page, finds the player that starts
  (`Runtime.queryObjects`, since WhatsApp's player is not in the page's tree), pauses it, and decodes its file in an
  isolated world to 16 kHz mono samples. Only a sound of the page's own origin, at most 5 MB, at most 5 minutes heard.
- `roost/voice/ears.py` cuts it at quiet places (`cuts.py`) and has the Mac's voice service write its words, with the
  names the owner uses as a hint and never the owner's own voice language.
- The words come back as escaped `<untrusted_page>` text and taint the run. The sound is never stored, logged or given
  to a model.
- "Play voice message" was classed as a send, because of the word "message". The whole labels in `PLAY_MESSAGE_WORDS`
  are now browsing, and only when the button itself shows nothing else (a play icon or a play label), so a name can't
  hide "Pay". Never in a dialog, on a link or as a form's submit.
- With On websites set to Ask me first, nothing is played and the bot says how to allow it.

## Georgian

Qwen3-ASR has no Georgian and writes it as Persian. Georgian therefore has a model of its own, loaded only for
`language="Georgian"` and fetched only by `make voice-georgian` (about 3 GB). When no language was given and the words
are mostly Arabic letters, the bot is told it may be Georgian.

Measured on 20 public recordings (FLEURS): 8.2% of letters wrong, 3.5% in the 16 without numbers, about 0.6 s for each
second of sound. Numbers are often wrong, so the result says to check them. Two faults were found and closed:

- It made up sentences for silence, a hum and a click. A piece is now heard only when Qwen3-ASR hears a voice in it.
- Pieces under 16 s with no timing made up endings. It runs with timing, in pieces of up to 16 s, and words timed at a
  piece's end or later are dropped.

## Limits

- The sender may see the message as played.
- One hearing at a time: a long Georgian message can hold up a call's hearing for up to about 20 s.
- Calls are not covered.
