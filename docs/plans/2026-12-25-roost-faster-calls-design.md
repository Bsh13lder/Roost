# Faster calls (owner, 2026-12-25)

**Why.** "Tune that model for delay and make it much better": in a call the user stops talking and then waits. The
target is a conversation: the bot's voice starts soon after the user stops, with no gaps, and never cuts the user off.

**Measured on the owner's Mac (2026-12-25), same voice model:** a short sentence takes 1.6 to 1.8 s to make whole and
its first sound is ready after 0.23 to 0.42 s; a long one takes 4.9 to 5.1 s and 0.25 to 0.48 s. Speech is made faster
than it plays. Hearing takes 0.4 to 1.2 s warm. The end-of-turn pause is 0.7 s. The bot's thinking time is not
measured yet.

## Approaches

1. **Pieces cut at quiet points (chosen).** The voice service makes a part as a stream and cuts it where the voice is
   quiet (between words); each piece is an ordinary small WAV and becomes the next numbered part. No change to the
   call's routes or frames, so the web and the phone app already installed get it at once. Costs a tiny pause at a cut,
   which falls where a pause belongs.
2. A progressive WAV per part. Both players load a part whole before playing, so both would need a new player, and
   endless WAVs behave differently per browser.
3. A smaller or other voice model. Streaming already starts in under half a second, and the Mac's memory is tight.

## What is built

- **F1 The voice speaks as it is made.** `Engine.speak_stream` yields sound as it comes; `roost/voice/pieces.py`
  (pure) cuts it; `POST /speak-stream` sends length-prefixed WAVs; `VoiceClient.speak_pieces` reads them and falls
  back to `/speak` when the service is older (404). `SpeakAhead` publishes each piece as a part. An interrupt closes
  the stream, so the Mac stops making sound nobody hears.
- **F2 Hearing starts during the pause.** After a short quiet the client sends the recording to be heard while it goes
  on listening. Still quiet at 0.7 s: that transcript is used. Talking again: it is dropped. The pause itself stays.
- **F3 A call thinks less.** A spoken run uses effort `low`, whatever the bot's effort in the chat; the model stays the
  one the user chose.
- **F4 The delay is logged.** Lengths and times only, never words: turn received, first words, first sound ready.

## Not changed

The voice, the models, the privacy pass, what a bot may do in a call, and the 0.7 s before the bot takes the turn.

## Done when

First sound of a reply's first sentence is ready in under 1 s on the owner's Mac (today 1.6 to 5 s), pieces join with
no cut words, the whole suites pass, and a real call on the Mac is timed before and after.
