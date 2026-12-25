"""``python -m roost.technician.login <bot_id>`` (and ``--status``): the owner signs Claude Code in from the Mac's
Terminal (docs/plans/2026-11-18-roost-technician.md, Task 5; owner decision 2026-11-18).

``make technician-login BOT=<id>`` runs ``claude auth login`` inside the bot's own box as ``coder``, so the login
lands in the box's ``/claude`` volume and Roost never holds it. ``--status`` prints two facts only (installed, signed
in) and nothing else from ``claude auth status``. Docker is called here directly, as argv lists, never via a shell."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from roost.keeper.app import BOT_ID_RE
from roost.keeper.technician import auth_status_argv, inspect_volume_argv, login_argv, version_argv
from roost.keeper.workspace_prefix import container_name

CONNECT_FIRST = "Ask the bot to connect Claude Code first."
NOT_RUNNING = "This bot's workspace isn't running. Ask the bot to run something in its workspace first, then try again."
BAD_BOT_ID = "Give the bot's id (a UUID), for example: make technician-login BOT=<id>"
STATUS_FLAG = "--status"
CHECK_TIMEOUT_S = 15


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=CHECK_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")


def _volume_exists(bot_id: str) -> bool:
    return _run(inspect_volume_argv(bot_id)).returncode == 0


def _box_running(bot_id: str) -> bool:
    outcome = _run(["docker", "inspect", "-f", "{{.State.Running}}", container_name(bot_id)])
    return outcome.returncode == 0 and outcome.stdout.strip() == "true"


def _installed(bot_id: str) -> bool:
    """Claude Code is really there: its own version check answers inside the running box."""
    return _box_running(bot_id) and _run(version_argv(bot_id)).returncode == 0


def _signed_in(bot_id: str) -> bool:
    outcome = _run(auth_status_argv(bot_id))
    if outcome.returncode != 0:
        return False
    try:
        data = json.loads(outcome.stdout)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("loggedIn") is True


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def status(bot_id: str) -> int:
    installed = _volume_exists(bot_id) and _installed(bot_id)
    print(f"installed: {_yes(installed)}")
    print(f"signed in: {_yes(installed and _signed_in(bot_id))}")
    return 0


def main(argv: list[str]) -> int:
    check_only = STATUS_FLAG in argv
    ids = [a for a in argv if a != STATUS_FLAG]
    if len(ids) != 1 or not BOT_ID_RE.match(ids[0]):
        print(BAD_BOT_ID, file=sys.stderr)
        return 2
    bot_id = ids[0]
    if check_only:
        return status(bot_id)
    if not _volume_exists(bot_id):
        print(CONNECT_FIRST)
        return 2
    if not _box_running(bot_id):
        print(NOT_RUNNING)
        return 2
    os.execvp("docker", login_argv(bot_id))
    return 0  # only reached when execvp is replaced in a test


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
