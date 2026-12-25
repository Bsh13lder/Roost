"""The Technician's gateway-side constants (docs/plans/2026-11-18-roost-technician.md, Task 4).

The task limit and the folder rule are the keeper's own (``roost/keeper/technician.py``, Task 3), so the bot's tools
refuse exactly what the keeper would."""

from __future__ import annotations

from typing import Final

from roost.keeper.technician import CLAUDE_TASK_MAX_CHARS, FOLDER_RE

__all__ = [
    "CLAUDE_FOLDER_RE", "CLAUDE_STEP_COMMAND_MAX_CHARS", "CLAUDE_STEP_PATH_MAX_CHARS", "CLAUDE_SUMMARY_STEPS_MAX",
    "CLAUDE_TASK_MAX_CHARS", "CLAUDE_WHY_MAX_CHARS", "CODER_USER", "KEEPER_CLAUDE_REQUEST_TIMEOUT_S",
    "TECHNICIAN_TOOLS", "WORKSPACE_ROOT",
]

CLAUDE_FOLDER_RE: Final = FOLDER_RE

# Ruling 8: every /workspace/claude/* call waits longer than the keeper's install bound, since a status or a start can
# wait on the box's lock behind a connect. Final fix M1: 600 s covers a connect's whole worst case (the volume, the
# box's remove and run, the install, the checks), not only the install.
KEEPER_CLAUDE_REQUEST_TIMEOUT_S: Final = 600

CLAUDE_WHY_MAX_CHARS: Final = 300
CODER_USER: Final = "coder"          # Ruling 9: the keeper's job JSON names a Claude Code job's user
WORKSPACE_ROOT: Final = "/workspace/"

# stream.summary: the newest steps kept, and how much of a command or a path one step line shows.
CLAUDE_SUMMARY_STEPS_MAX: Final = 40
CLAUDE_STEP_COMMAND_MAX_CHARS: Final = 80
CLAUDE_STEP_PATH_MAX_CHARS: Final = 120

TECHNICIAN_TOOLS: Final = frozenset({"connect_claude_code", "claude_code", "claude_code_status", "sign_out_claude_code"})
