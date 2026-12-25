"""The one place a run's files get their numbers (files to bots): 1-based, oldest first, what you sent in this
chat (at most ``CHAT_FILES_PROMPT_MAX``) and then the mail attachments a bot kept here (at most
``MAIL_FILES_PROMPT_MAX``), so mail never hides yours. ``read_file_sent`` and ``mac_save_file`` take a number from
here."""

from __future__ import annotations

from roost.constants import BOT_FILES_PROMPT_MAX, CHAT_FILES_PROMPT_MAX, MAIL_FILES_PROMPT_MAX
from roost.files.store import ChatFileStore, FileMeta

YOU: str = "you"
MAIL: str = "mail"
BOT: str = "bot"
SENT_SOURCES: frozenset[str] = frozenset({YOU, MAIL, BOT})   # what a bot may read or save by number
OUTSIDE_SOURCES: frozenset[str] = frozenset({MAIL, BOT})     # whose names came from outside: never in a clean prompt


async def numbered_files(store: ChatFileStore, user_id: str, thread_id: str) -> tuple[FileMeta, ...]:
    """The files you sent in this thread, oldest first, then the files bots fetched (the newest
    ``BOT_FILES_PROMPT_MAX``), then its kept mail attachments; position + 1 is a number."""
    yours = await store.files_in(user_id, thread_id, CHAT_FILES_PROMPT_MAX, source=YOU)
    fetched = await store.bot_files(user_id, thread_id, BOT_FILES_PROMPT_MAX)
    return yours + fetched + await store.mail_files(user_id, thread_id, MAIL_FILES_PROMPT_MAX)


def file_at(files: tuple[FileMeta, ...], number: int) -> FileMeta | None:
    """The file with this number, or None."""
    return files[number - 1] if 1 <= number <= len(files) else None
