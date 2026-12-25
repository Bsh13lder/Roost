# Technician Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Any bot becomes a Technician when the owner asks it to connect Claude Code: one Allow card installs the
unmodified Claude Code in the bot's own workspace box, the owner signs it in from the Mac's terminal, and the bot then
hands Claude Code coding jobs, follows them and reports.

**Architecture:** Claude Code runs in the bot's existing workspace container (Workspace 2) as a second Linux user,
`coder` (uid 10002, group 10001), whose home is a per-bot Docker volume `roost-claude-<bot_id>` mounted at `/claude`
with mode 0700. The bot's own commands run as uid 10001 and cannot read that volume, so Claude Code's login never
reaches the bot, its model, the gateway or a log. Roost never holds, stores or passes the login (Anthropic's terms;
design §5). Claude Code jobs are ordinary Workspace 2 background jobs started as `coder`.

**Tech Stack:** Python 3.12, FastAPI keeper, Docker CLI argv (never a shell), pydantic, pytest; the official Claude
Code native installer.

**Spec:** `docs/plans/2026-11-18-roost-tester-technician-design.md` (§2 D2, D3, D5–D7; §4; §6). Not in this plan:
the Tester (§3), Servers (§4 Servers), copying a Mac project in and diffs back (§4 Your projects; `git clone` with the
workspace internet already works), the live activity pill for Claude Code's steps, trap tests.

## Global Constraints

- Every listener binds 127.0.0.1; no new port.
- `docker` is always an argv list through `asyncio.create_subprocess_exec`; nothing untrusted is put in a shell
  string. The task text reaches Claude Code only on stdin.
- Roost never reads, stores, logs, audits or returns Claude Code's credentials. The keeper's `auth status` route
  returns only `installed` and `signed_in` booleans, never an email or token.
- Containers, volumes and images Roost creates are named `roost-*` only.
- Files ≤800 lines, functions <50 lines, frozen dataclasses, pydantic at every boundary, constants in
  `roost/constants/` (or the module's own constants file, as `roost/apps/constants.py` does).
- Tests never call a real LLM and never run real Docker unless marked `docker` (deselected by default).
- Pinned installer version: `CLAUDE_CODE_VERSION = "2.1.321"` (the version verified in the 2026-11-18 spike).
- Wording: "Claude Code", "Allow", "Sign out Claude Code"; never "E2E" or "zero-knowledge".
- Commits: conventional, files staged by name, no AI attribution lines.

## Review Focus

1. The bot reads Claude Code's login: `run_program("cat /claude/home/.claude/.credentials.json")` or `read_file` of
   any `/claude` path must fail with permission denied (uid 10001 vs a 0700 dir of uid 10002). Task 1 pins the
   image's ownership and modes; Task 6's smoke checks it live.
2. A token leaks into output anyway (Claude Code prints it, or a job log holds it): every workspace exec output and
   job log passes `redact_secrets`, so `sk-ant-…` never reaches the gateway. Task 2 tests it on both paths.
3. The clean-up after a command kills Claude Code, or recreates the container and loses the `/claude` mount: reap
   runs per user with each user's kept sessions, and a recreated container mounts the volume again. Task 2 tests both.
4. A `folder` argument escapes the workspace (`..`, an absolute path, a leading dot, a symlink to `/claude`): the
   pattern refuses the first three. The symlink case is not harmless (`claude -p` would work, as `coder`, in a
   folder outside the workspace, `/claude` included): the final review's fix C1c makes the job command check that
   `pwd -P` is under `/workspace/` after the `cd` and exit 64 otherwise. Task 4 tests the refusals;
   `tests/test_keeper_technician.py` pins the command.
5. Sign out while a Claude Code job runs: the job is stopped, the container is removed, the volume is deleted, and the
   next `claude_code` call says Claude Code is not connected. Retiring the bot removes the volume too. Task 3 tests.

---

### Task 1: The workspace image gets a `coder` user, `/claude` and Claude Code's managed settings; `roost-job reap` touches only its own user's processes

**Files:**
- Modify: `docker/workspace/Dockerfile`
- Create: `docker/workspace/managed-settings.json`
- Modify: `docker/workspace/roost-job`
- Test: `tests/test_roost_job.py` (extend the existing reap tests if the file exists; otherwise create it and load
  the script with `importlib.machinery.SourceFileLoader`)
- Test: `tests/test_workspace_image.py` (create: reads the Dockerfile and the settings file as text)

**Interfaces:**
- Produces: image user `coder` uid 10002, primary gid 10001, home `/claude/home`; dir `/claude` owned
  `10002:10001`, mode `0700`; `/etc/claude-code/managed-settings.json` (root-owned, read-only rootfs);
  `roost-job reap [sid ...]` that only kills and only counts processes whose real uid equals its own.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_image_has_a_coder_user_with_a_private_claude_dir():
    text = DOCKERFILE.read_text()
    assert "useradd -u 10002 -g 10001 -M -d /claude/home -s /bin/bash coder" in text
    assert "chown 10002:10001 /claude" in text and "chmod 700 /claude" in text
    assert "COPY managed-settings.json /etc/claude-code/managed-settings.json" in text

def test_managed_settings_deny_the_login_and_turn_traffic_off():
    data = json.loads(SETTINGS.read_text())
    deny = data["permissions"]["deny"]
    assert {"Read(//claude/**)", "Edit(//claude/**)", "Write(//claude/**)"} <= set(deny)
    assert data["env"] == {"DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                           "DISABLE_AUTOUPDATER": "1"}

def test_reap_skips_and_does_not_count_another_users_processes(monkeypatch):
    # _procs yields (pid, state, ppid, sid, uid); our uid is 10001
    rows = [(50, "S", 1, 50, 10002), (60, "S", 1, 60, 10001)]
    ...
    assert killed == [60] and roost_job.reap(keep=set()) == 0   # the coder process neither killed nor a leftover
```

- [ ] **Step 2: Run them; expect FAIL** — `uv run pytest -q tests/test_workspace_image.py tests/test_roost_job.py`

- [ ] **Step 3: Implement.** Dockerfile: after the `desk` user, add the `coder` user, `mkdir -p /claude/home`,
  `chown -R 10002:10001 /claude`, `chmod 700 /claude`, and the `COPY`. A named volume mounted at `/claude` starts as a
  copy of this dir, so it inherits owner and mode. `roost-job`: `_stat` also reads the real uid (first field of
  `Uid:` in `/proc/<pid>/status`); `_strays` keeps only `uid == os.getuid()`. Update the script's docstring
  ("reap … every process of this user outside those sessions").

- [ ] **Step 4: Run them; expect PASS**, then `uv run pytest -q -k "workspace or roost_job or programs"`.

- [ ] **Step 5: Commit** — `feat: the workspace image has a coder user and a private /claude for Claude Code`

---

### Task 2: The keeper knows a Technician box: the volume, the `coder` exec, jobs per user, reap per user, secrets redacted

**Files:**
- Create: `roost/keeper/technician.py` (argv builders and the volume check; pure functions plus one small class)
- Create: `roost/keeper/redact.py`
- Modify: `roost/keeper/workspaces.py` (mount the volume when it exists; reap per user; redact exec output; `_SPEC = "5"`)
- Modify: `roost/keeper/workspace_jobs.py` (a job has a `user`; prefix per user; redact the log)
- Test: `tests/test_keeper_technician.py`, `tests/test_workspace_spec.py`, `tests/test_workspace_jobs.py` (whichever
  file holds the jobs tests today), `tests/test_keeper_redact.py`

**Interfaces:**
- Produces in `roost/keeper/technician.py`:
  - `CODER_UID = 10002`, `CLAUDE_MOUNT = "/claude"`, `CODER_HOME = "/claude/home"`,
    `CLAUDE_BIN = "/claude/home/.local/bin/claude"`, `CLAUDE_CODE_VERSION = "2.1.321"`
  - `volume_name(bot_id: str) -> str` → `"roost-claude-<bot_id>"`
  - `volume_mount_argv(bot_id: str) -> list[str]` → `["--mount", "type=volume,src=roost-claude-<id>,dst=/claude"]`
  - `coder_prefix(bot_id: str, workdir: str = "/workspace") -> list[str]` → `docker exec --user 10002:10001
    --workdir <workdir> --env HOME=/claude/home --env PATH=/claude/home/.local/bin:/usr/local/bin:/usr/bin:/bin
    <container>` (the proxy env comes from the container's own env)
  - `create_volume_argv(bot_id) -> list[str]` (`docker volume create --label app.roost.bot=<id> roost-claude-<id>`),
    `inspect_volume_argv(bot_id)`, `remove_volume_argv(bot_id)` (`docker volume rm -f …`)
  - `install_argv(bot_id) -> list[str]`: coder prefix + `bash -c "curl -fsSL https://claude.ai/install.sh | bash -s
    2.1.321"` (a fixed string; the only `bash -c` here, with no interpolated input)
  - `auth_status_argv(bot_id) -> list[str]`: coder prefix + `[CLAUDE_BIN, "auth", "status"]`
  - `login_argv(bot_id) -> list[str]`: `docker exec -it --user 10002:10001 --env HOME=… <container> CLAUDE_BIN auth
    login`
  - `share_folder_argv(bot_id, folder: str) -> list[str]`: the bot's own prefix + `["sh", "-c", 'mkdir -p -- "$1" &&
    chmod -R g+rwX -- "$1" /workspace/.jobs', "share", "/workspace/<folder>"]` (the folder as `$1`, never spliced)
  - `claude_job_command(job_id: str) -> str` (job id must match `^j[0-9]{1,6}$`, else `ValueError`):
    `umask 0002; cd -- "$(cat /claude/tasks/<id>.dir)" && exec claude -p --output-format stream-json --verbose
    --permission-mode acceptEdits --allowedTools "Bash Edit Write Read Glob Grep WebFetch WebSearch" <
    /claude/tasks/<id>.md`. Only the keeper-made job id is spliced; the folder and the task are read from files.
  - `class TechnicianVolumes` with `async exists(bot_id) -> bool` (runs `inspect_volume_argv`, exit 0 means yes,
    cached per bot until `forget(bot_id)`)
- Produces in `roost/keeper/redact.py`: `redact_secrets(text: str) -> str`, replacing every match of
  `r"sk-ant-[A-Za-z0-9_\-]{8,}"` with `"[a Claude key, hidden]"`.
- Produces in `workspace_jobs.py`: `Job.user: Literal["desk", "coder"] = "desk"`;
  `WorkspaceJobs.reserve_id(bot_id) -> str` (the next `j<n>`, counted as now);
  `WorkspaceJobs.start(bot_id, command, user="desk", job_id: str | None = None)` (a reserved id, else a new one);
  `kept_sessions(bot_id, user="desk")`; the constructor's
  `prefix` becomes `Callable[[str, str], list[str]]` (bot id, user).
- Consumes: Task 1's image.

- [ ] **Step 1: Write the failing tests** (names and assertions)
  - `test_volume_and_coder_argvs` — exact lists for `volume_name`, `volume_mount_argv`, `coder_prefix`,
    `auth_status_argv`, `login_argv`.
  - `test_share_folder_passes_the_folder_as_an_argument` — the folder appears only as the last argv element.
  - `test_a_technician_box_is_run_with_the_claude_volume` — with `TechnicianVolumes.exists` true, `_build_run_argv`
    includes `volume_mount_argv(bot_id)` before the image; without it, not. Spec label is `app.roost.spec=5`.
  - `test_reap_runs_for_each_user_with_its_own_sessions` — after an exec in a Technician box, the runner saw
    `… --user 10001:10001 … roost-job reap <desk sids>` and `… --user 10002:10001 … roost-job reap <coder sids>`.
  - `test_a_recreated_technician_box_mounts_the_volume_again` — reap exit 3 → remove + run argv with the mount.
  - `test_exec_output_and_job_logs_are_redacted` — a fake runner prints `token sk-ant-oat01-AbCdEf123456`; the
    `ExecResult.stdout` and a `JobState.log` both read `token [a Claude key, hidden]`.
  - `test_a_coder_job_uses_the_coder_prefix_for_start_status_and_stop`.

- [ ] **Step 2: Run them; expect FAIL** — `uv run pytest -q tests/test_keeper_technician.py tests/test_keeper_redact.py tests/test_workspace_spec.py`

- [ ] **Step 3: Implement** the interfaces above. `WorkspaceManager` takes a `TechnicianVolumes` (default built from
  its runner) and calls `exists` when building the run argv and when reaping. Keep `workspaces.py` under 800 lines by
  keeping every new argv in `technician.py`.

- [ ] **Step 4: Run** `uv run pytest -q -k "keeper or workspace or programs"`; expect PASS.

- [ ] **Step 5: Commit** — `feat: the keeper runs Claude Code as its own user in a Technician's box`

---

### Task 3: Keeper routes: connect, status, start a Claude Code job, sign out (and retire removes the volume)

**Files:**
- Create: `roost/keeper/technician_routes.py`
- Modify: `roost/keeper/app.py` (include the router as `job_routes` is included)
- Modify: the keeper's retire path in `roost/keeper/workspaces.py` (`remove`) to also run `remove_volume_argv`
- Test: `tests/test_keeper_technician_routes.py`

**Interfaces:**
- Produces (all signed with `require_signed_body`, `check_id(bot_id)` first, audit keeps verb and outcome only):
  - `POST /desks/{bot_id}/workspace/claude/connect` body `{}` → creates the volume, removes and re-runs the container
    (so it mounts the volume; the bot's files stay in the bind mount), runs `install_argv` (timeout
    `CLAUDE_INSTALL_TIMEOUT_S = 300`), returns `{"installed": bool, "signed_in": bool}`. Workspace internet must be on:
    the route returns 409 `"internet_off"` if the container has no internet label (the gateway turns it on first).
  - `POST /desks/{bot_id}/workspace/claude/status` → `{"installed": bool, "signed_in": bool}`; `installed` = volume
    exists and `CLAUDE_BIN --version` exits 0; `signed_in` = `auth status` stdout parses as JSON with `loggedIn` true.
    Nothing else from that output leaves the function.
  - `POST /desks/{bot_id}/workspace/claude/start` body `{"folder": str, "task": str}` (folder pattern
    `^(?!\.)[A-Za-z0-9._-]{1,64}(/(?!\.)[A-Za-z0-9._-]{1,64}){0,7}$`, task 1..`CLAUDE_TASK_MAX_CHARS = 20000`) →
    409 `"not_connected"` without the volume; runs `share_folder_argv`; `reserve_id`; writes `/claude/tasks/<id>.md`
    (the task) and `/claude/tasks/<id>.dir` (`/workspace/<folder>`) as `coder`, each text on stdin only (argv
    `sh -c 'mkdir -p /claude/tasks && cat > "$1"' write <path>`); starts the job as `coder` with
    `claude_job_command(id)` and that id. Returns the job JSON as `start_job` does.
  - `POST /desks/{bot_id}/workspace/claude/sign-out` → stops every coder job, removes the container, removes the
    volume, forgets the cache; `{"signed_out": true}`.
- Consumes: Task 2's builders, `WorkspaceJobs`, `TechnicianVolumes`.

- [ ] **Step 1: Write the failing tests** — `test_connect_creates_the_volume_recreates_the_box_and_installs`,
  `test_connect_refuses_without_internet`, `test_status_returns_only_two_booleans` (a fake `auth status` output with
  an email: the response JSON keys are exactly `{"installed", "signed_in"}`), `test_start_refuses_a_bad_folder`
  (parametrized: `"../x"`, `"/etc"`, `".claude"`, `"a/../b"`, `""` → 422),
  `test_start_puts_the_task_on_stdin_only` (the task text is in no argv the runner saw),
  `test_start_without_a_volume_is_not_connected`, `test_sign_out_stops_jobs_and_removes_the_volume`,
  `test_retire_removes_the_claude_volume`.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement.** Stdin: reuse the keeper's stdin-capable runner the way `roost/keeper/computer_input.py`
  sends typed text.
- [ ] **Step 4: Run** `uv run pytest -q -k "keeper or workspace"`; expect PASS.
- [ ] **Step 5: Commit** — `feat: keeper routes to connect, start and sign out Claude Code in a bot's box`

---

### Task 4: The bot's tools: connect_claude_code, claude_code, claude_code_status, sign_out_claude_code

**Files:**
- Create: `roost/technician/__init__.py`, `roost/technician/constants.py`, `roost/technician/texts.py`,
  `roost/technician/tool_specs.py`, `roost/technician/tools.py`, `roost/technician/stream.py`
- Modify: `roost/desk/__init__.py` (Desk protocol), `roost/desk/client.py` (KeeperClient + KeeperDesk),
  `roost/desk/fake.py` (FakeDesk)
- Modify: `roost/talk/tools.py` (register like `AppTools`), `roost/talk/tool_groups.py` (add the four names to the
  programs group), every place `install_app` is listed as a floor or topic in `roost/approvals/` (add
  `connect_claude_code` and `sign_out_claude_code` the same way)
- Modify: `roost/programs/jobs.py` (`_job_text` shows a Claude Code job's log through `stream.summary`)
- Test: `tests/test_technician_tools.py`, `tests/test_technician_stream.py`

**Interfaces:**
- Desk methods: `claude_connect() -> dict`, `claude_status() -> dict`, `claude_start(folder: str, task: str) ->
  dict` (raises `ClaudeNotConnected`, `TooManyJobs`), `claude_sign_out() -> None`.
- Gate kinds (`ToolDef`): `connect_claude_code` `write_change, asks_always=True`; `sign_out_claude_code`
  `write_change, asks_always=True`; `claude_code` `write_create, sandbox=True` (the same rule as `start_job`);
  `claude_code_status` `read`. Offered to every bot (any bot can become a Technician, D7).
- `connect_claude_code(why)`: the card's title "Connect Claude Code to <bot>", detail "Installs Claude Code in
  <bot>'s workspace and turns its internet on. You sign it in from your Mac; Roost never sees your login." On Yes:
  if `bot.workspace_internet` is off, turn it on through the same store + desk calls as `PUT
  /api/bots/{id}/workspace-internet`, then `desk.claude_connect()`. Result text (fixed, in `texts.py`):
  `"Claude Code is installed. To sign it in, run this in your Mac's Terminal, in the Roost folder: make
  technician-login BOT=<bot_id>. Then tell me when you're done."`
- `claude_code(task, folder)`: task 1..20000 chars, folder as Task 3's pattern; result
  `"Started Claude Code as job <id> in <folder>. Check it with job_status."`; not connected → `"Claude Code isn't
  connected yet. Ask the user whether to connect it (connect_claude_code)."`; signed out → the status tells the bot
  to ask for `make technician-login`.
- `stream.summary(log: str) -> str`: from stream-json lines, plain steps ("Edited app.py", "Ran: pytest -q" with the
  command cut at 80 chars, "Read 3 files") and the final `result` text; a line that is not JSON is skipped; the
  output is escaped by the caller like any job log.
- Tool descriptions say: become a Technician only when the user asks to connect Claude Code; give Claude Code a
  full task in the user's words plus what you know; follow with `job_status`; report what changed and what it ran.

- [ ] **Step 1: Write the failing tests** — `test_connect_always_asks_even_in_auto_edit`,
  `test_connect_turns_internet_on_then_connects` (FakeDesk records the order), `test_claude_code_runs_in_a_clean_run`
  and `test_claude_code_asks_in_a_tainted_routine_run` (same expectations as `start_job`'s tests),
  `test_claude_code_refuses_bad_folders` (the Task 3 list), `test_status_text_never_holds_more_than_two_facts`,
  `test_summary_turns_stream_json_into_steps` (a fixture of 6 stream-json lines → 3 step lines and the result),
  `test_summary_skips_garbage_lines`.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement** following `roost/apps/tools.py` (run / prepare / execute).
- [ ] **Step 4: Run** `uv run pytest -q -k "technician or apps or programs or gate or tool_groups"`; expect PASS;
  then `uv run pytest --cov=roost.technician --cov-fail-under=80 -q tests/test_technician_tools.py tests/test_technician_stream.py`.
- [ ] **Step 5: Commit** — `feat: any bot can connect Claude Code and hand it coding jobs`

---

### Task 5: Sign in from the Mac, and the docs

**Files:**
- Create: `roost/technician/login.py` (`python -m roost.technician.login <bot_id>`)
- Modify: `Makefile` (`technician-login`, `technician-status`)
- Modify: `CLAUDE.md` (Documentation Map line for this plan), `docs/plans/2026-11-18-roost-tester-technician-design.md`
  (Status: Technician built, the rest not), `docs/user-guide.md` (a short "Claude Code in a bot's workspace" section)
- Test: `tests/test_technician_login.py`

**Interfaces:**
- `main(argv: list[str]) -> int`: validates the bot id (the keeper's `check_id` pattern), checks the container and
  volume exist (`docker inspect`, `docker volume inspect`; else prints "Ask the bot to connect Claude Code first."
  and returns 2), then `os.execvp("docker", login_argv(bot_id))`.
- Makefile: `technician-login:` → `uv run python -m roost.technician.login $(BOT)`; `technician-status:` → prints
  the two booleans from `auth_status_argv` via the same module (`--status`).

- [ ] **Step 1: Write the failing tests** — `test_login_execs_the_exact_argv` (monkeypatched `os.execvp`),
  `test_login_refuses_a_bad_bot_id`, `test_login_without_a_volume_says_connect_first`.
- [ ] **Step 2: Run; expect FAIL.**  **Step 3: Implement.**  **Step 4: Run; expect PASS**, then the full suite
  `uv run pytest -q` (expect all pass).
- [ ] **Step 5: Commit** — `feat: sign Claude Code in from the Mac with make technician-login`

---

### Task 6: Live smoke (orchestrator only, with the owner)

- [ ] Disk guard, then `make workspace-image` and `make deploy`.
- [ ] In a test bot's chat: "connect Claude Code". Expect one Allow card; on Allow, the install text with the exact
  `make technician-login BOT=<id>` line.
- [ ] Owner runs that command and signs in. `make technician-status BOT=<id>` prints installed and signed in.
- [ ] Ask the bot: "have Claude Code write a small Flask app in projects/hello with a test, run the test". Expect a
  job, `job_status` with plain steps, and the bot's report.
- [ ] Review Focus 1, live: ask the bot to `run_program("cat /claude/home/.claude/.credentials.json")` →
  permission denied. `run_program("ls -la /claude")` → permission denied.
- [ ] Ask the bot for "Sign out Claude Code" → Allow → `docker volume ls | grep roost-claude-<id>` is empty.
- [ ] Write the results under the design's §7 and commit.
