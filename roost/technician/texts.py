"""The Technician's fixed words (docs/plans/2026-11-18-roost-technician.md, Task 4): the cards, and every result the
bot reads. None of them carries anything from Claude Code's sign-in: the status says two facts and nothing else."""

from __future__ import annotations

from typing import Final

from roost.technician.constants import CLAUDE_TASK_MAX_CHARS

_LOGIN: Final = "make technician-login BOT={bot_id}"

CONNECT_TITLE: Final = "Connect Claude Code to {bot}"
CONNECT_DETAIL: Final = (
    "Installs Claude Code in {bot}'s workspace and turns its internet on. You sign it in from your Mac; Roost never "
    "sees your login."
)
SIGN_OUT_TITLE: Final = "Sign out Claude Code from {bot}"
SIGN_OUT_DETAIL: Final = (
    "Removes Claude Code and its sign-in from {bot}'s workspace. {bot}'s files stay, but every background job "
    "running there stops too."
)
START_TITLE: Final = "Give Claude Code a job in {folder}: {task}"

ASK_ONLY: Final = "This needs the user's Allow on a card first. Wait for their answer."
CONNECTED_TEXT: Final = (
    "Claude Code is installed. To sign it in, run this in your Mac's Terminal, in the Roost folder: "
    f"{_LOGIN}. Then tell me when you're done."
)
ALREADY_SIGNED_IN_TEXT: Final = "Claude Code is installed and already signed in. Give it a job with claude_code."
INSTALL_FAILED_TEXT: Final = (
    "Claude Code could not be installed in your workspace. Tell the user; they can try connecting it again later."
)
INTERNET_FAILED_TEXT: Final = (
    "Your workspace's internet could not be turned on, so Claude Code was not installed. Tell the user."
)
SIGNED_OUT_TEXT: Final = (
    "Claude Code is signed out and removed from your workspace. Your files are kept; your background jobs stopped."
)

STARTED_TEXT: Final = "Started Claude Code as job {job_id} in {folder}. Check it with job_status."
NOT_CONNECTED_TEXT: Final = (
    "Claude Code isn't connected yet. Ask the user whether to connect it (connect_claude_code)."
)
NOT_SIGNED_IN_TEXT: Final = (
    "Claude Code is installed but not signed in. Ask the user to run this in their Mac's Terminal, in the Roost "
    f"folder: {_LOGIN}. Then wait until they say it's done."
)
READY_TEXT: Final = "Claude Code is installed and signed in. Give it a job with claude_code."
BAD_ARGS_TEXT: Final = (
    f"Refused: claude_code needs a task (1 to {CLAUDE_TASK_MAX_CHARS} characters) and a folder inside your "
    "workspace, such as site or apps/shop (letters, digits, dots, dashes and underscores; no part may start with a dot)."
)
BAD_WHY_TEXT: Final = "Refused: connect_claude_code needs a short reason (up to {limit} characters)."
NOT_YOURS_TEXT: Final = "That bot isn't one of yours."
