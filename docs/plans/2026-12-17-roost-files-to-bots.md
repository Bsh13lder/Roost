# Files to bots and Proton Drive (Part 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner can send any bot a file (PDF first) from the web, the phone, or Android's Share menu; a bot can read it and save it into a granted Mac folder such as the Proton Drive folder, which may now be granted.

**Architecture:** A new sealed per-user file store beside `chat_media` (schema v57 `chat_files`), uploaded per thread and attached to a message by `file_ids`; one text extractor (`roost/files/text.py`) serves the bot's `read_file_sent` and `mac_read`; `mac_save_file` writes a sent file through the keeper's existing atomic create; the keeper's deny list opens only direct children of `~/Library/CloudStorage/`. The phone picks and receives files through a small native channel (no new Flutter package).

**Tech Stack:** Python 3.12, FastAPI, aiosqlite, pdfplumber (present), python-docx (MIT, new), openpyxl (MIT, new); React + TypeScript (web); Flutter + Kotlin (phone).

**Spec:** `docs/plans/2026-12-17-roost-files-and-google-design.md` (Part 1, the owner's answers, Cozy). Parts 2 and 3 get their own plans later.

## Global Constraints

- Every listener binds 127.0.0.1; ports unchanged (gateway 18800, keeper 18801).
- Every user-content column is `enc:v2` with `user_aad(user_id, "<table>:<column>")`; `user_id` in every query's `WHERE`; another user's id gives 404.
- Schema changes are additive migrations in `roost/db/migrations.py` (next is 57).
- Licences: MIT/Apache-2.0/BSD/ISC/MPL-2.0/HPND only; never PyMuPDF; the phone adds no package (native Kotlin channel instead).
- Tests use temp dirs, never call a real model, never touch the real `~/Library`.
- Files ≤800 lines, functions <50 lines, frozen dataclasses, pydantic at every boundary, constants in `roost/constants/`.
- Cozy: plain words only on screen ("Couldn't read this file", never "parse error"); no setting to configure.
- A file's text is outside content: reading it taints the run (design, "Taint (my call)").
- Git: stage by name, conventional messages, no AI attribution lines, no push.

## Review Focus

1. A PDF that is password-protected, broken, scanned (no text) or huge: the bot gets one plain sentence ("I couldn't read text from contract.pdf: it may be a scan or locked."), never a stack trace or a hang. → Task 2 tests.
2. Saving where a file of that name exists: a new name "<stem> (2).<ext>", never an overwrite, even in a race. → Task 5 test.
3. A Proton Drive file that is cloud-only and slow to fetch: the read gives up after the keeper's limit with "That file isn't downloaded on the Mac yet; open it once in Finder." → Task 4 test (a fake slow read).
4. Several files shared at once with one unsupported (a .zip): the supported ones go, the sheet says "Skipped: archive.zip (Roost can't read this kind of file yet)." → Task 8 test.
5. Another user's file id in `file_ids`, `GET /api/files/{id}`, `read_file_sent` or `mac_save_file`: 404 / "No such file", never the file. → Tasks 1, 3, 5 tests.

---

### Task 1: The sealed file store and its routes

**Files:**
- Create: `roost/files/__init__.py`, `roost/files/kinds.py`, `roost/files/store.py`, `roost/gateway/routes/files.py`
- Modify: `roost/db/migrations.py` (Migration 57), `roost/constants/media.py`, `roost/gateway/routes/threads.py` (`file_ids` on send), `roost/talk/store.py` `message_out` (a `files` list), the app factory that includes routers
- Test: `tests/test_files_store.py`, `tests/test_files_routes.py`

**Interfaces:**
- Produces: `FileKind = Literal["pdf","text","markdown","csv","docx","xlsx","image"]`; `sniff_kind(name: str, data: bytes) -> FileKind | None` (magic bytes first: `%PDF-`, `PK\x03\x04` + `word/` or `xl/` member; text kinds by extension and valid UTF-8; images by the existing picture check); `ChatFileStore(config)` with `add(user_id, thread_id, name, kind, data, *, source: Literal["you","mail","drive"]="you") -> StoredFile`, `get(user_id, file_id) -> StoredFile | None` (bytes decrypted), `usable(user_id, thread_id, ids) -> bool`, `attach(user_id, message_id, ids) -> None`, `files_in(user_id, thread_id, limit) -> tuple[FileMeta, ...]` (newest `limit`, returned oldest first); `FileMeta(id, name, kind, size, source, created_at)`; routes `POST /api/threads/{thread_id}/files` (multipart `file`) → `FileMeta` JSON, `GET /api/files/{file_id}` → the bytes with its content type and `Content-Disposition: attachment; filename*=`; `file_ids: list[str]` on `POST /api/threads/{id}/messages`; every message JSON gains `files: [FileMeta…]`.
- Constants: `CHAT_FILE_MAX_BYTES = 25 * 1024 * 1024`, `CHAT_FILES_PER_MESSAGE = 10`, `CHAT_FILE_NAME_MAX_CHARS = 120`, `CHAT_FILES_PROMPT_MAX = 20`.
- Schema v57 `chat_files(id, user_id, thread_id, message_id NULL, name_sealed, kind, mime, bytes, source, blob, created_at)`, AAD `chat_files:name` and `chat_files:blob`; indexes on `(user_id, thread_id, created_at)` and `(user_id, message_id)`; a deleted thread deletes its files (same path as `chat_media`).

- [ ] **Step 1: Write the failing tests**: `test_a_pdf_is_kept_sealed_and_comes_back_whole` (add, raw row's blob starts `enc:v2`, `get` returns the same bytes and name); `test_sniff_kind_reads_magic_not_the_name` (a PDF named `x.txt` is `pdf`; a zip named `x.pdf` is None; a `.docx` with `word/document.xml` is `docx`); `test_upload_refuses_an_unknown_kind_and_a_too_big_file_in_plain_words` (415 "Roost can't read this kind of file yet.", 413 "That file is bigger than 25 MB."); `test_another_users_file_is_404_everywhere` (GET, and `file_ids` on send → 404); `test_a_sent_message_lists_its_files` (`files[0].name == "contract.pdf"`); `test_eleven_files_on_one_message_are_refused`.
- [ ] **Step 2: Run them**: `uv run pytest tests/test_files_store.py tests/test_files_routes.py -q`; expected: FAIL (module missing).
- [ ] **Step 3: Implement** the migration, `kinds.py`, `store.py` (mirror `roost/media/store.py`: base64 then `encrypt`), the routes (mirror `roost/gateway/routes/media.py`'s capped read; the name is cut to `CHAT_FILE_NAME_MAX_CHARS` and stripped of `/`, `\`, control characters), `file_ids` validation beside `media_ids` in `threads.py` (a message may carry text, pictures and files; with files the text may be empty), and `files` in `message_out`.
- [ ] **Step 4: Run** the two test files and `uv run pytest tests -q -k "media or thread or message or migration"`; expected: PASS.
- [ ] **Step 5: Commit** `feat(files): a sealed file store, upload and download routes, and files on messages (schema v57)`.

### Task 2: One text extractor for every kind

**Files:**
- Create: `roost/files/text.py`
- Modify: `pyproject.toml` / `uv.lock` (python-docx, openpyxl), `roost/constants/media.py`, the licence allowlist test if it pins Python deps
- Test: `tests/test_files_text.py` (fixtures built in the test: a two-page PDF via the existing test helper or pdfplumber-readable bytes in `tests/fixtures/files/`, a tiny `.docx` and `.xlsx` made with the libraries)

**Interfaces:**
- Consumes: `roost.computer_use.pdf_text` (`PdfUnreadable`, the page mark style).
- Produces: `async file_text(data: bytes, kind: FileKind, *, page: int = 1, find: str | None = None) -> FileText`; `FileText(text: str, page: int, pages: int | None, more: bool)`; `class FileUnreadable(Exception)` with a plain `reason` (`locked`, `scan`, `broken`, `too_slow`). Text is cut to `FILE_TEXT_MAX_CHARS = 30_000` per call; a PDF is read `FILE_PDF_PAGES_PER_CALL = 20` pages from `page`; `.xlsx` is each sheet as `## <sheet>` then rows as tab-separated lines; `find` returns the matching lines with 2 lines around, at most 50 hits. Parsing runs in a worker thread under `FILE_PARSE_TIMEOUT_S = 20`.

- [ ] **Step 1: Write the failing tests**: `test_pdf_reads_by_pages_and_says_more` (page 1 of 25 pages → `more is True`, `pages == 25`, text holds `--- page 1 ---`); `test_a_locked_pdf_is_locked` ; `test_a_pdf_with_no_text_is_a_scan`; `test_docx_paragraphs_in_order`; `test_xlsx_sheets_and_rows`; `test_find_returns_lines_with_context`; `test_a_slow_parse_gives_up` (monkeypatch the parser to sleep past a 0.1 s timeout → `reason == "too_slow"`).
- [ ] **Step 2: Run**: `uv run pytest tests/test_files_text.py -q`; expected FAIL.
- [ ] **Step 3: Implement** `file_text` (pdfplumber for PDF; python-docx paragraphs and table cells; openpyxl `read_only=True, data_only=True`; text kinds decoded UTF-8 with replacement), add the two dependencies with `uv add python-docx openpyxl`.
- [ ] **Step 4: Run** the test file and the licence gate tests (`uv run pytest tests -q -k licen`); expected PASS.
- [ ] **Step 5: Commit** `feat(files): read text from PDF, Word, Excel and text files, by pages, with plain failures`.

### Task 3: The bot reads what you sent

**Files:**
- Create: `roost/files/tools.py`, `roost/files/tool_specs.py`
- Modify: the run's prompt builder where owner pictures are listed (`roost/talk/run_request.py` or its helper), `roost/talk/tool_groups.py` (core), the gate's kind table (`read`), `roost/talk/plain_steps.py` ("Read contract.pdf"), the taint marking for tool results
- Test: `tests/test_files_tools.py`

**Interfaces:**
- Consumes: `ChatFileStore.files_in`, `ChatFileStore.get`, `file_text`.
- Produces: tool `read_file_sent(file: int, page?: int, find?: str)`: `file` is the number shown in the run's list ("Files you sent in this chat: 1. contract.pdf (PDF, 2.1 MB) …", at most `CHAT_FILES_PROMPT_MAX`, oldest first, only `source="you"` files of this thread); its result is escaped `<untrusted_file name="…">…</untrusted_file>` plus "(page 1 of 25; ask for page 21 next)" when `more`; the run is tainted after it.

- [ ] **Step 1: Write the failing tests**: `test_the_run_lists_the_files_you_sent_numbered_oldest_first`; `test_read_file_sent_reads_page_one_and_taints_the_run`; `test_a_number_not_in_the_list_is_no_such_file`; `test_another_threads_file_is_not_listed`; `test_an_unreadable_pdf_is_one_plain_sentence` (Review Focus 1).
- [ ] **Step 2–4:** run (FAIL), implement, run with `uv run pytest tests -q -k "files or tool_groups or plain_steps or gate"` (PASS).
- [ ] **Step 5: Commit** `feat(files): read_file_sent, the bot reads a file you sent (outside content)`.

### Task 4: Proton Drive's folder may be granted, and mac_read reads documents

**Files:**
- Modify: `roost/keeper/macfs/deny.py`, `roost/constants/approvals.py`, `roost/keeper/macfs/ops_read.py` + `routes.py` (a `binary` read up to `MAC_READ_DOC_MAX_BYTES = 25 * 1024 * 1024`, returned base64), `roost/mac/tools.py` (`mac_read` sends `binary` for `.pdf/.docx/.xlsx` and runs `file_text`), `roost/mac/tool_specs.py` (description: "Read a text, PDF, Word or Excel file…", `page` and `find`)
- Test: `tests/test_macfs_deny.py` (extend), `tests/test_mac_read_documents.py`

**Interfaces:**
- Produces: `MAC_CLOUD_STORAGE_PARTS = ("Library", "CloudStorage")`; `is_denied_path` allows `home/Library/CloudStorage/<child>` and below (the child's name still passes `is_denied_name`), and nothing else under `~/Library`; `mac_read(folder, path, page?, find?)`.

- [ ] **Step 1: Write the failing tests**: `test_a_cloud_drive_folder_may_be_granted` (`~/Library/CloudStorage/ProtonDrive-a@b.me-folder` and a file under it → not denied); `test_the_rest_of_library_stays_denied` (`~/Library`, `~/Library/CloudStorage` itself, `~/Library/Mail`, `~/Library/CloudStorageX/y` → denied); `test_mac_read_reads_a_pdf_by_pages` (fake files); `test_a_slow_cloud_file_gives_up_in_plain_words` (Review Focus 3: the fake read raises the keeper's timeout → "That file isn't downloaded on the Mac yet; open it once in Finder.").
- [ ] **Step 1b (Cozy):** the web's Add a folder sheet (Your Mac: folders) gains one line under its button: "Proton Drive, iCloud Drive and Dropbox are under Locations in the window that opens. If your Mac asks whether Roost may use files in it, choose Allow." (a vitest asserting the line).
- [ ] **Step 2–4:** run (FAIL), implement, run `uv run pytest tests -q -k "macfs or mac_"` (PASS).
- [ ] **Step 5: Commit** `feat(mac): a cloud drive folder such as Proton Drive may be shared, and mac_read reads PDF, Word and Excel`.

### Task 5: Save a file you sent into a Mac folder

**Files:**
- Modify: `roost/keeper/macfs/ops_write.py` + `routes.py` (create with `data_b64`, `free_name: bool`), `roost/mac/write_tools.py` (new `mac_save_file`), `roost/mac/tool_specs.py`, `roost/talk/tool_groups.py`, `roost/approvals/topics.py` (`files`), the gate kind table (`write_create`), `roost/mac/activity.py` (line "Saved contract.pdf to Proton Drive / Private / Lawyer" with Open and Undo)
- Test: `tests/test_mac_save_file.py`, keeper test beside the existing create tests

**Interfaces:**
- Consumes: `ChatFileStore.get`, the files list numbering from Task 3, the keeper's `create_new`.
- Produces: tool `mac_save_file(file: int, folder: str, path: str)`: `path` is the folder path inside the grant plus the file name (default the sent name); missing parent folders are made (`parents`); with `free_name` the keeper picks "<stem> (2).<ext>", "(3)"… atomically (`O_EXCL` retry, at most 50); Undo moves it to the Trash like `mac_write_new`'s Undo.

- [ ] **Step 1: Write the failing tests**: `test_save_writes_the_exact_bytes_as_a_new_file`; `test_a_taken_name_becomes_name_2_never_overwrites` (Review Focus 2, including two saves racing); `test_save_asks_or_runs_like_mac_write_new` (gate kind `write_create`, topic `files`); `test_another_users_file_number_is_no_such_file`; `test_undo_moves_it_to_the_trash`.
- [ ] **Step 2–4:** run (FAIL), implement, run `uv run pytest tests -q -k "mac_ or macfs or gate"` (PASS).
- [ ] **Step 5: Commit** `feat(mac): mac_save_file saves a file you sent into a shared folder, never over another`.

### Task 6: Files in the web chat

**Files:**
- Modify: `web/src/components/chat/ComposerPlus.tsx` (+ "File"), `web/src/components/chat/useMediaTray.ts` / `MediaTray.tsx` (file chips in the tray), `web/src/components/chat/MessageMedia.tsx` (or a new `MessageFiles.tsx`: icon, name, size, opens `GET /api/files/{id}`), the API client and message types (`files`)
- Test: `web/src/components/chat/__tests__/files.test.tsx` (vitest), `web/e2e/files.spec.ts` (scripted gateway: attach a PDF, send, the chip shows, download works)

- [ ] **Step 1: Write the failing tests**: the tray shows "contract.pdf · 2.1 MB" with a remove ✕; send carries `file_ids`; a 415 shows "Roost can't read this kind of file yet."; the message shows the chip and its link.
- [ ] **Step 2–4:** run `cd web && npm test -- files` (FAIL), implement, run `npm test` and `npm run size` (PASS, within budget).
- [ ] **Step 5: Commit** `feat(web): send a bot files, and file chips in the chat`.

### Task 7: Files in the phone chat

**Files:**
- Create: `mobile/android/app/src/main/kotlin/.../FilesChannel.kt` (MethodChannel `roost/files`: `pick` opens `ACTION_OPEN_DOCUMENT` with the allowed MIME types and multiple selection, returns `[{name, bytes}]` read through the content resolver, capped at 25 MB each), `mobile/lib/media/file_chip.dart`
- Modify: `mobile/android/.../MainActivity.kt` (register the channel), `mobile/lib/media/attach_sheet.dart` (+ "File"), `attachments.dart` / `media_tray.dart` (file items), `message_media.dart` (file chips: tap downloads to the phone's Downloads and opens it with the system viewer through the existing FileProvider), the send call (`file_ids`), `mobile/pubspec.yaml` + `lib/app_version.dart` → 1.0.88+89
- Test: `mobile/test/media/files_test.dart` (fake channel and adapter)

- [ ] **Step 1: Write the failing tests**: picking two files puts two chips in the tray; send posts each to `/api/threads/t1/files` then the message with both `file_ids`; a 413 shows "That file is bigger than 25 MB."; a message with `files` shows the chip with name and size.
- [ ] **Step 2–4:** run `cd mobile && flutter test test/media/files_test.dart` (FAIL), implement, run `flutter test` and `flutter analyze` (PASS).
- [ ] **Step 5: Commit** `feat(mobile): send a bot files from the chat's +, and file chips (1.0.88)`.

### Task 8: Share → Roost from any app

**Files:**
- Modify: `mobile/android/app/src/main/AndroidManifest.xml` (intent filters on the main activity: `SEND` and `SEND_MULTIPLE` for `application/pdf`, `text/*`, `image/*`, the `.docx` and `.xlsx` MIME types), `FilesChannel.kt` (`shared` returns the files of the launching or new intent, once), `mobile/lib/media/share_in.dart` (new: the sheet: "Send to" bot list with the main bot first, an optional line, Send; skipped files named in one line)
- Test: `mobile/test/media/share_in_test.dart`

**Interfaces:**
- Consumes: Task 7's upload and send calls.
- Produces: on app start or resume with shared files, the share sheet opens over the current screen; Send goes to the picked bot's chat and opens it.

- [ ] **Step 1: Write the failing tests**: shared files open the sheet with the main bot preselected; Send uploads and sends as your message and opens that chat; Review Focus 4 (a `.zip` among them → "Skipped: archive.zip (Roost can't read this kind of file yet)."); nothing shared → no sheet.
- [ ] **Step 2–4:** run (FAIL), implement, run `flutter test` and `flutter analyze` (PASS); build once with `flutter build apk --debug` to check the manifest.
- [ ] **Step 5: Commit** `feat(mobile): Share → Roost from any app, PDFs included`.

### Task 9: Docs and the live check

**Files:**
- Modify: `CLAUDE.md` (Documentation Map line for this plan and the design), the design's "As built" section

- [ ] **Step 1:** Add the Documentation Map line (files store v57, `read_file_sent`, `mac_save_file`, the CloudStorage exception, Share → Roost, phone 1.0.88) and an "As built" section listing any change from this plan.
- [ ] **Step 2:** Full suites: `uv run pytest -q`, `cd web && npm test && npm run size`, `cd mobile && flutter test`.
- [ ] **Step 3:** Commit `docs: files to bots and Proton Drive as built`.
- [ ] **Step 4 (orchestrator, with the owner):** rebuild the gateway and keeper, publish 1.0.88, grant the Proton Drive folder from the web (Your Mac: folders), share a PDF from the Proton Mail app to the main bot, and ask it to save it to "Private / Lawyer" and say what it says.
