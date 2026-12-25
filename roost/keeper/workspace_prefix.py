"""The name of a bot's workspace container and the ``docker exec`` prefix its own user's commands follow.

Shared by ``roost/keeper/workspaces.py`` and the Technician box's argv builders (``roost/keeper/technician.py``,
docs/plans/2026-11-18-roost-technician.md, Task 2), which both need them without importing each other."""

from __future__ import annotations

CONTAINER_PREFIX = "roost-desk-"
CONTAINER_UID = 10001
CONTAINER_GID = 10001
WORKDIR = "/workspace"
# W2: every command's home is in the bind mount, so pip's user installs and npm's global ones stay.
HOME = f"{WORKDIR}/.home"
EXEC_ENV = (
    f"PATH={HOME}/.local/bin:{HOME}/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    f"HOME={HOME}",
    f"NPM_CONFIG_PREFIX={HOME}/.npm-global",
    "PIP_BREAK_SYSTEM_PACKAGES=1",
    "PIP_DISABLE_PIP_VERSION_CHECK=1",
)


def container_name(bot_id: str) -> str:
    return f"{CONTAINER_PREFIX}{bot_id}"


def desk_prefix(bot_id: str) -> list[str]:
    """``docker exec`` as the bot's user in /workspace with the fixed env, up to the container name."""
    env = [part for value in EXEC_ENV for part in ("--env", value)]
    return ["docker", "exec", "--user", f"{CONTAINER_UID}:{CONTAINER_GID}", "--workdir", WORKDIR, *env,
            container_name(bot_id)]
