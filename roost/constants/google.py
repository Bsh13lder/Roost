"""Google mail and Drive (docs/plans/2026-12-17-roost-files-and-google-design.md): the user's own Google app and accounts."""

from __future__ import annotations

from typing import Final

GOOGLE_ACCOUNTS_PER_USER_MAX: Final = 5
GOOGLE_ACCOUNT_NAME_MAX: Final = 30
GOOGLE_CLIENT_ID_RE: Final = r"^[0-9]{6,}-[a-z0-9]{10,}\.apps\.googleusercontent\.com$"
GOOGLE_CLIENT_SECRET_MAX: Final = 200
GOOGLE_SIGNIN_REMIND_AFTER_DAYS: Final = 5        # a "testing" app's sign-in lasts 7 days; remind before it ends
GOOGLE_TESTING_SIGNIN_DAYS: Final = 7

GOOGLE_SCOPE_OPENID: Final = "openid"
GOOGLE_SCOPE_EMAIL: Final = "email"
GOOGLE_SCOPE_GMAIL_MODIFY: Final = "https://www.googleapis.com/auth/gmail.modify"
GOOGLE_SCOPE_GMAIL_SEND: Final = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_SCOPE_DRIVE_FILE: Final = "https://www.googleapis.com/auth/drive.file"

# Signing in and talking to Google (task 2). Google is reached only at these fixed hosts; accounts.google.com is
# the browser's alone (the sign-in page), so the gateway's own client never goes there.
GOOGLE_HOSTS: Final = frozenset({
    "oauth2.googleapis.com", "openidconnect.googleapis.com", "gmail.googleapis.com", "www.googleapis.com",
})
GOOGLE_AUTH_URL: Final = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_HOST: Final = "oauth2.googleapis.com"
GOOGLE_TOKEN_PATH: Final = "/token"
GOOGLE_REVOKE_PATH: Final = "/revoke"
GOOGLE_USERINFO_HOST: Final = "openidconnect.googleapis.com"
GOOGLE_USERINFO_PATH: Final = "/v1/userinfo"
GOOGLE_CALLBACK_PATH: Final = "/api/google/callback"
GOOGLE_TIMEOUT_S: Final = 20.0
GOOGLE_RESPONSE_MAX_BYTES: Final = 2_000_000
GOOGLE_STATE_TTL_S: Final = 600
GOOGLE_PENDING_MAX: Final = 20
GOOGLE_TOKEN_EARLY_S: Final = 60                  # an access token is used until 60 s before Google's expiry
GOOGLE_TOKEN_DEFAULT_LIFE_S: Final = 3600
GOOGLE_PKCE_VERIFIER_BYTES: Final = 64            # 86 URL-safe characters (RFC 7636 allows 43 to 128)
GOOGLE_STATE_BYTES: Final = 32
GOOGLE_ENV: Final = "ROOST_GOOGLE"                # "fake": a scripted Google for the E2E (roost/google/fake.py)
GOOGLE_FAKE_MODE: Final = "fake"
GOOGLE_REDACTED: Final = "[hidden]"

# Reading Gmail (task 3). Gmail is read on the fixed host alone, its paths built here, never from a model's argument.
GMAIL_HOST: Final = "gmail.googleapis.com"
GMAIL_MESSAGES_PATH: Final = "/gmail/v1/users/me/messages"
GMAIL_LABELS_PATH: Final = "/gmail/v1/users/me/labels"
GMAIL_ID_RE: Final = r"^[A-Za-z0-9_-]{6,64}$"     # Gmail's own message ids: never a slash or a dot
GMAIL_ATTACHMENT_ID_RE: Final = r"^[A-Za-z0-9_-]{1,4096}$"   # Gmail's attachment ids are long; still no slash
MAIL_SEARCH_MAX: Final = 25
MAIL_SEARCH_DEFAULT: Final = 10
MAIL_QUERY_MAX_CHARS: Final = 500
MAIL_TEXT_MAX_CHARS: Final = 30_000
MAIL_ATTACHMENT_MAX_BYTES: Final = 25 * 1024 * 1024
MAIL_ATTACHMENT_RESPONSE_MAX_BYTES: Final = 36_000_000   # 25 MB in base64 inside Google's JSON
MAIL_ID_SHORT_CHARS: Final = 8                    # a mail id is "<account short>:<gmail id>"
MAIL_FETCH_CONCURRENCY: Final = 8                 # messages read side by side for one search
MAIL_FILES_PROMPT_MAX: Final = 10                 # mail attachments a run lists after the files you sent
MAIL_SUBJECT_SHOWN_MAX: Final = 120
MAIL_SENDER_SHOWN_MAX: Final = 80

# Sorting Gmail (task 4): label, archive, mark and trash, each with an Undo line in the chat.
GMAIL_BATCH_MODIFY_PATH: Final = "/gmail/v1/users/me/messages/batchModify"
MAIL_IDS_PER_CALL_MAX: Final = 50
MAIL_CHANGES_PER_RUN_MAX: Final = 300
MAIL_RUNS_COUNTED_MAX: Final = 500                # runs whose change counts are kept in memory (oldest dropped)
MAIL_LABELS_PER_CALL_MAX: Final = 10
MAIL_LABEL_NAME_MAX: Final = 100
MAIL_TRASH_LISTED_MAX: Final = 10                 # the Trash card lists this many "From · Subject" lines
MAIL_INBOX_LABEL: Final = "INBOX"
MAIL_UNREAD_LABEL: Final = "UNREAD"
# Labels mail_label never adds or removes: trash and spam ask through mail_trash's card; the rest are Gmail's own.
MAIL_LABELS_REFUSED: Final = frozenset({"TRASH", "SPAM", "SENT", "DRAFT", "CHAT"})

# Drafts and sending (task 5): plain text only, no attachments in this build; sending always asks (or runs on the
# owner's own clear words through the owner-chat reviewer).
GMAIL_SEND_PATH: Final = "/gmail/v1/users/me/messages/send"
GMAIL_DRAFTS_PATH: Final = "/gmail/v1/users/me/drafts"
MAIL_RECIPIENTS_MAX: Final = 10                   # To and Cc together
MAIL_ADDRESS_MAX_CHARS: Final = 254
MAIL_SEND_SUBJECT_MAX: Final = 300
MAIL_SEND_TEXT_MAX_CHARS: Final = 20_000
MAIL_REFERENCES_KEPT_MAX: Final = 10              # a reply's References: the newest message ids of its thread
MAIL_MESSAGE_ID_RE: Final = r"^<[^<>\s\"]{1,250}>$"
MAIL_REPLY_PREFIX: Final = "Re: "

# Google Drive's Roost folder (task 6): drive.file only, so Roost sees only what it made or was given. Every file
# lives under one "Roost" folder at the top of the account's Drive, found again by name and appProperties.roost=1.
DRIVE_HOST: Final = "www.googleapis.com"
DRIVE_FILES_PATH: Final = "/drive/v3/files"
DRIVE_UPLOAD_PATH: Final = "/upload/drive/v3/files"
DRIVE_FOLDER_MIME: Final = "application/vnd.google-apps.folder"
DRIVE_DOC_MIME: Final = "application/vnd.google-apps.document"
DRIVE_SHEET_MIME: Final = "application/vnd.google-apps.spreadsheet"
DRIVE_EXPORTS: Final = {DRIVE_DOC_MIME: ("text/plain", "text"), DRIVE_SHEET_MIME: ("text/csv", "csv")}
DRIVE_ROOT_NAME: Final = "Roost"
DRIVE_ROOT_PROPERTY: Final = "roost"              # appProperties.roost = "1" marks Roost's own folder
DRIVE_ROOT_PROPERTY_VALUE: Final = "1"
DRIVE_ID_RE: Final = r"^[A-Za-z0-9_-]{10,200}$"   # Drive's own file ids: never a slash, a dot or a quote
DRIVE_LIST_MAX: Final = 50
DRIVE_FOLDER_PART_MAX: Final = 60                 # each part of a folder path such as "Lawyer / 2026"
DRIVE_FOLDER_DEPTH_MAX: Final = 5
DRIVE_FREE_NAME_MAX: Final = 50                   # "contract (2).pdf" … "contract (50).pdf"
DRIVE_FILE_MAX_BYTES: Final = 25 * 1024 * 1024    # saved or read
DRIVE_READ_RESPONSE_MAX_BYTES: Final = DRIVE_FILE_MAX_BYTES + 1024
DRIVE_SHARE_ROLES: Final = ("reader", "commenter")
DRIVE_PATH_SEP: Final = " › "
