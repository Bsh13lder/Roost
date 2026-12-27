"""What ``hear_voice`` says back, in fixed words."""

from __future__ import annotations

HEAR_NOT_PLAY_TEXT = ("That number is not a play button, so I pressed nothing. Give the number of the voice message's "
                      "own play button from your newest look.")
HEAR_ASK_FIRST_TEXT = ("The user set On websites to Ask me first, so I didn't play it: the sender may see it as played. Tell "
                       "them they can switch On websites to Click freely (the chat's mode button) to let me listen.")
HEAR_OFF_TEXT = ("I can't listen right now: Roost's voice service isn't running on the user's Mac. Nothing was played. "
                 "Say so plainly; never guess what the message says.")
HEAR_NO_SOUND_TEXT = "I pressed play but no sound started. Look again, then try once more."
HEAR_SOUND_FAILED_TEXT = ("I couldn't read that sound ({why}). Tell the user you couldn't listen to it; never guess what "
                          "it says.")
HEAR_FAILED_TEXT = ("I got the voice message but couldn't make out its words just now. Try once more, or tell the user; "
                    "never guess what it says.")
HEAR_EMPTY_TEXT = "I listened, and heard no words in it."
HEAR_WHAT = "Voice message, {seconds} seconds, as heard (a name or number may be wrong)"
HEAR_CUT_NOTE = "It is longer than {minutes} minutes: these are only its first {minutes} minutes."
HEAR_TEXT_CUT_NOTE = "There were more words than fit here; the rest is left out."
HEAR_GEORGIAN_NOTE = ("Georgian numbers, dates and prices are often misheard: if one matters, ask the person to write it "
                      "before you act on it.")
HEAR_MAYBE_GEORGIAN_NOTE = ("If this person writes in Georgian, this is wrong: Georgian is often mistaken for Persian. "
                            "Call hear_voice again with language=\"Georgian\".")
