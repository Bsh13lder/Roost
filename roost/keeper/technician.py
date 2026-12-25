"""A Technician's box: Claude Code in a bot's own workspace (docs/plans/2026-11-18-roost-technician.md, Task 2).

A Technician's workspace container mounts a per-bot Docker volume, ``roost-claude-<bot_id>``, at ``/claude``; Claude
Code's home (``/claude/home``) and its credentials live there, owned by the image's ``coder`` user (uid 10002, the
bot's group 10001) in a 0700 directory the bot's own user cannot read. Every ``docker`` call here is an argv list;
the one ``bash -c`` (the pinned installer) is a fixed string, a folder is passed as ``$1`` and never spliced, and the
only value put in a job's shell line is the keeper-made job id.

Final review fixes: a ``coder`` job keeps its log and exit files in ``/claude/jobs`` (``ROOST_JOBS_DIR``), never in
the bot-writable ``/workspace/.jobs`` (C1b); the share touches only the bot's own files (C2); the job runs with no
hooks, only coder's own settings and git's hooks and fsmonitor off (C1a), and only when its real folder is inside
/workspace (C1c); the owner's sign-in records its session so a clean-up never kills it (I1).

The volume itself is created and removed only by the Technician routes (sign in, sign out, retire); the workspace's
clean-up and spec remake never remove it."""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Sequence

from roost.keeper.workspace_jobs import JOB_ID_PATTERN
from roost.keeper.workspace_prefix import CONTAINER_GID, CONTAINER_UID, WORKDIR, container_name, desk_prefix

CODER_UID = 10002
CLAUDE_MOUNT = "/claude"
CODER_HOME = f"{CLAUDE_MOUNT}/home"
CLAUDE_BIN = f"{CODER_HOME}/.local/bin/claude"
CLAUDE_CODE_VERSION = "2.1.321"
CLAUDE_INSTALL_TIMEOUT_S = 300
CLAUDE_TASK_MAX_CHARS = 20000

_VOLUME_PREFIX = "roost-claude-"
_LABEL_KEY = "app.roost.bot"
_CODER_USER = f"{CODER_UID}:{CONTAINER_GID}"
_CODER_PATH = f"{CODER_HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"
CODER_JOBS_DIR = f"{CLAUDE_MOUNT}/jobs"          # C1b: coder-only, under the 0700 /claude
LOGIN_SID_FILE = f"{CODER_HOME}/.roost-login-sid"   # I1: read by ``roost-job reap`` run as coder
_LOGIN = f'cut -d" " -f6 /proc/$$/stat > {LOGIN_SID_FILE}; exec {CLAUDE_BIN} auth login'
JOB_FOLDER_OUTSIDE_EXIT = 64                     # C1c: the folder's real path left /workspace
_INSTALL = f"curl -fsSL https://claude.ai/install.sh | bash -s {CLAUDE_CODE_VERSION}"
# C2: only what the bot's own user owns gets the group bits (chmod on coder's files would fail the share). Symlinks
# are skipped: chmod follows a link it is given, so a link to a root-owned file or a dangling one would fail it.
_SHARE = f'mkdir -p -- "$1" && find "$1" -user {CONTAINER_UID} ! -type l -exec chmod g+rwX {{}} +'
_TASKS_DIR = f"{CLAUDE_MOUNT}/tasks"
# A task file is written from stdin; its path (built from the keeper's job id alone) is ``$1``.
_WRITE = f'mkdir -p {_TASKS_DIR} && cat > "$1"'
_TASK_FILE = re.compile(re.escape(_TASKS_DIR) + "/" + JOB_ID_PATTERN.strip("^$") + r"\.(md|dir)")
_ALLOWED_TOOLS = "Bash Edit Write Read Glob Grep WebFetch WebSearch"
# C1a: a project's git hooks and fsmonitor (bot-writable files) never run as coder.
_NO_GIT_HOOKS = ("export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null "
                 "GIT_CONFIG_KEY_1=core.fsmonitor GIT_CONFIG_VALUE_1=false")
# C1c: the folder may be a symlink the bot planted; its real path must stay inside /workspace.
_INSIDE = f'case "$(pwd -P)" in {WORKDIR}/*) ;; *) exit {JOB_FOLDER_OUTSIDE_EXIT} ;; esac'
# A folder inside /workspace: no "..", no absolute path, no leading dot in any part (the route checks it too).
FOLDER_RE = re.compile(r"^(?!\.)[A-Za-z0-9._-]{1,64}(/(?!\.)[A-Za-z0-9._-]{1,64}){0,7}$")
_NO_SUCH_VOLUME = "no such volume"
_VOLUME_CALL_TIMEOUT_S = 10.0

Runner = Callable[[Sequence[str], float], Awaitable[Any]]


class VolumeCheckFailed(RuntimeError):
    """Docker gave no clear answer about the Claude volume (a timeout, the daemon away): neither yes nor no."""


def volume_name(bot_id: str) -> str:
    return f"{_VOLUME_PREFIX}{bot_id}"


def volume_mount_argv(bot_id: str) -> list[str]:
    return ["--mount", f"type=volume,src={volume_name(bot_id)},dst={CLAUDE_MOUNT}"]


def coder_prefix(bot_id: str, workdir: str = WORKDIR) -> list[str]:
    """``docker exec`` as ``coder`` up to the container name; the proxy env comes from the container's own env."""
    return ["docker", "exec", "--user", _CODER_USER, "--workdir", workdir,
            "--env", f"HOME={CODER_HOME}", "--env", f"PATH={_CODER_PATH}",
            "--env", f"ROOST_JOBS_DIR={CODER_JOBS_DIR}", container_name(bot_id)]


def create_volume_argv(bot_id: str) -> list[str]:
    return ["docker", "volume", "create", "--label", f"{_LABEL_KEY}={bot_id}", volume_name(bot_id)]


def inspect_volume_argv(bot_id: str) -> list[str]:
    return ["docker", "volume", "inspect", volume_name(bot_id)]


def remove_volume_argv(bot_id: str) -> list[str]:
    return ["docker", "volume", "rm", "-f", volume_name(bot_id)]


def install_argv(bot_id: str) -> list[str]:
    return [*coder_prefix(bot_id), "bash", "-c", _INSTALL]


def version_argv(bot_id: str) -> list[str]:
    return [*coder_prefix(bot_id), CLAUDE_BIN, "--version"]


def auth_status_argv(bot_id: str) -> list[str]:
    return [*coder_prefix(bot_id), CLAUDE_BIN, "auth", "status"]


def login_argv(bot_id: str) -> list[str]:
    """The owner's own sign-in, in a terminal on the Mac (never run by the keeper's routes). Its session id goes
    where only coder can write, so ``roost-job reap`` as coder spares it (I1)."""
    return ["docker", "exec", "-it", "--user", _CODER_USER, "--env", f"HOME={CODER_HOME}", container_name(bot_id),
            "sh", "-c", _LOGIN]


def share_folder_argv(bot_id: str, folder: str) -> list[str]:
    """As the bot's user: make the folder and let the group (``coder``) write what the bot owns in it."""
    if not FOLDER_RE.fullmatch(folder):
        raise ValueError("the folder must be a plain path inside the workspace")
    return [*desk_prefix(bot_id), "sh", "-c", _SHARE, "share", f"{WORKDIR}/{folder}"]


def task_file_paths(job_id: str) -> tuple[str, str]:
    """The job's task file and folder file in the volume, named by the keeper's own job id."""
    if not re.fullmatch(JOB_ID_PATTERN, job_id):
        raise ValueError("not a job id")
    return f"{_TASKS_DIR}/{job_id}.md", f"{_TASKS_DIR}/{job_id}.dir"


def write_file_argv(bot_id: str, path: str) -> list[str]:
    """As ``coder`` with stdin open: ``cat`` stdin into ``path``. The text itself never enters an argv."""
    if not _TASK_FILE.fullmatch(path):
        raise ValueError("not a task file")
    return ["docker", "exec", "-i", *coder_prefix(bot_id)[2:], "sh", "-c", _WRITE, "write", path]


def claude_job_command(job_id: str) -> str:
    """The shell line ``roost-job start`` runs as ``coder``: the folder and the task are read from files. Only
    coder's own settings load (``--setting-sources user``), never the project's."""
    if not re.fullmatch(JOB_ID_PATTERN, job_id):
        raise ValueError("not a job id")
    return (f'umask 0002; {_NO_GIT_HOOKS}; cd -- "$(cat {_TASKS_DIR}/{job_id}.dir)" && {_INSIDE} && '
            f"exec claude -p --setting-sources user --output-format stream-json --verbose "
            f'--permission-mode acceptEdits --allowedTools "{_ALLOWED_TOOLS}" < {_TASKS_DIR}/{job_id}.md')


class TechnicianVolumes:
    """Whether a bot's Claude volume exists, asked of Docker once per bot until ``forget``. Only a clear answer
    (it exists, or Docker says there is no such volume) counts and is kept; anything else raises
    ``VolumeCheckFailed`` and is asked again next time, so a hiccup never makes a Technician's box without /claude."""

    def __init__(self, run: Runner) -> None:
        self._run = run
        self._known: dict[str, bool] = {}

    async def exists(self, bot_id: str) -> bool:
        if bot_id in self._known:
            return self._known[bot_id]
        outcome = await self._run(inspect_volume_argv(bot_id), _VOLUME_CALL_TIMEOUT_S)
        found = outcome.returncode == 0 and not outcome.timed_out
        stderr = outcome.stderr.decode("utf-8", errors="replace").lower()
        if not found and (outcome.timed_out or _NO_SUCH_VOLUME not in stderr):
            raise VolumeCheckFailed(f"the Claude volume of bot {bot_id} could not be checked")
        self._known = {**self._known, bot_id: found}
        return found

    def forget(self, bot_id: str) -> None:
        self._known = {k: v for k, v in self._known.items() if k != bot_id}
