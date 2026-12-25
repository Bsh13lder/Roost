"""Approval modes and Your Mac: folders."""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

# Approval modes and Your Mac (roost/approvals/, roost/mac/, roost/keeper/macfs/)
APPROVAL_MODES: Final = ("ask", "auto_edit", "plan")
NEW_BOT_APPROVAL_MODE: Final = "auto_edit"   # owner, 2026-11-03: ordinary changes go straight through
# Full auto for a new bot (owner, 2026-11-03): its own model reviews a button Roost can't read. The v36 column's
# SQLite default stays 0 (migrations are additive), so the store writes this on create.
NEW_BOT_AUTO_REVIEW: Final = True
APPROVAL_TOPICS: Final = (
    "files", "tasks", "money", "notes", "documents", "projects", "memory", "team", "routines", "posting",
    "mail",
)
LOCKED_TOPICS: Final = frozenset({"posting"})
APPROVAL_PLAN_MAX_STEPS: Final = 20
APPROVAL_EDIT_TEXT_MAX: Final = 4000   # the words you send back with a Proposal's Edit
APPROVAL_TITLE_MAX_CHARS: Final = 120
APPROVAL_STEPS_MAX_BYTES: Final = 4_000_000
APPROVAL_DIFF_SHOWN_LINES: Final = 400
APPROVAL_ROW_SHOWN_CHARS: Final = 300   # a card row's text is cut here; "Open full" shows all of it
APPROVAL_ROW_MAX_DEPTH: Final = 6       # lists and objects nested deeper than this cannot be shown, so no card
MAC_GRANTS_MAX: Final = 20
MAC_LABEL_MAX_CHARS: Final = 40
MAC_SESSION_MINUTES: Final = 120
MAC_PICK_ARGV: Final = ("/usr/bin/osascript", "-e", 'POSIX path of (choose folder with prompt "Choose a folder for Roost")')
MAC_PICK_TIMEOUT_S: Final = 120
MAC_PICK_REQUEST_TIMEOUT_S: Final = 130
MAC_REQUEST_TIMEOUT_S: Final = 15
MAC_LIST_MAX_ENTRIES: Final = 500
MAC_FIND_MAX_HITS: Final = 200
MAC_FIND_MAX_ENTRIES: Final = 20_000
MAC_FIND_MAX_SECONDS: Final = 5
MAC_FIND_TEXT_FILE_MAX_BYTES: Final = 1_000_000
MAC_FIND_TEXT_TOTAL_MAX_BYTES: Final = 50_000_000
MAC_FIND_SNIPPETS: Final = 3
MAC_FIND_SNIPPET_CHARS: Final = 160
MAC_FIND_QUERY_MAX_CHARS: Final = 200
MAC_NAME_MAX_CHARS: Final = 120
MAC_READ_MAX_BYTES: Final = 1_000_000
MAC_READ_DOC_MAX_BYTES: Final = 25 * 1024 * 1024   # a PDF, Word or Excel file read as bytes (sent base64)
# mac_read turns these into text with roost.files.text.file_text; the kind is confirmed from the bytes.
MAC_READ_DOC_KINDS: Final = MappingProxyType({".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx"})
MAC_WRITE_EXTS: Final = (".md", ".txt", ".csv")
# mac_save_file (files to bots): the kinds of file you can send, saved as their own bytes, never over another file.
MAC_SAVE_EXTS: Final = (".pdf", ".docx", ".xlsx", ".txt", ".md", ".markdown", ".csv", ".jpg", ".jpeg", ".png", ".webp")
MAC_SAVE_MAX_BYTES: Final = 25 * 1024 * 1024        # CHAT_FILE_MAX_BYTES: one sent file
MAC_SAVE_B64_MAX_CHARS: Final = (MAC_SAVE_MAX_BYTES + 2) // 3 * 4
MAC_SAVE_FREE_NAME_MAX: Final = 50                  # "<stem> (2).<ext>" ... "(50)": then the name counts as taken
MAC_SAVE_REQUEST_TIMEOUT_S: Final = 60
MAC_PATH_MAX_PARTS: Final = 32
MAC_STAT_MAX_PATHS: Final = 50
MAC_BACKUPS_KEEP: Final = 20
MAC_BACKUPS_MAX_DAYS: Final = 30
MAC_OPS_PER_MINUTE: Final = 60
MAC_WRITES_PER_RUN: Final = 20
MAC_WRITES_WINDOW_S: Final = 600
MAC_GRANT_PUSH_INTERVAL_S: Final = 30
MAC_DENY_ROOTS: Final = ("/System", "/Library", "/usr", "/bin", "/sbin", "/etc", "/private", "/var", "/opt",
                         "/Applications", "/Volumes")
MAC_DENY_HOME_DIRS: Final = ("Library", "Roost", "Roost-review", ".Trash")
# The one way into ~/Library: a cloud drive's own folder straight under ~/Library/CloudStorage (Proton Drive,
# iCloud Drive through File Provider, Dropbox ...) and what is under it. The parent itself stays denied.
MAC_CLOUD_STORAGE_PARTS: Final = ("Library", "CloudStorage")
MAC_DENY_HOME_PATHS: Final = ("Desktop/Code_Projects/lazyclaw/data",)
MAC_DENY_NAME_GLOBS: Final = ("*.env", ".env*", "*.pem", "*.key", "*.p12", "id_*", "*.keychain*", "credentials*",
                              "*.sqlite", "*.db")
MAC_TRASH_DIR: Final = ".roost-trash"
OBSIDIAN_TRASH_DIR: Final = ".trash"
MAC_TMP_INFIX: Final = ".roost-tmp-"
