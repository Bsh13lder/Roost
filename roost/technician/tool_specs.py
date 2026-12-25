"""The Technician's tools and their gate kinds (docs/plans/2026-11-18-roost-technician.md, Task 4; design D7: any bot
can become a Technician, so every bot is offered them).

connect_claude_code and sign_out_claude_code always ask (an Allow card, in every mode and in tainted runs too);
claude_code acts only on the bot's own workspace, so it runs in a clean run and asks in a tainted one, like
start_job, but with no owner-chat exception (final fix I3: its user holds the login and has full internet, so a run
that read outside content asks even in your own chat); claude_code_status is a read."""

from __future__ import annotations

from roost.llm.types import ToolSpec
from roost.talk.tool_def import ToolDef
from roost.technician.constants import CLAUDE_TASK_MAX_CHARS, CLAUDE_WHY_MAX_CHARS

CONNECT_SPEC = ToolSpec(
    name="connect_claude_code",
    description=(
        "Become a Technician: ask the user to connect Claude Code (Anthropic's coding agent) in your own workspace. "
        "Use it only when the user asks you to connect Claude Code or to use it for coding. Nothing installs until "
        "they say Allow on a card; it turns your workspace's internet on. Then the user signs it in from their Mac. "
        "Stop and wait for the answer."
    ),
    input_schema={
        "type": "object",
        "properties": {"why": {"type": "string", "description": (
            f"One short sentence: what the user wants it for (up to {CLAUDE_WHY_MAX_CHARS} characters).")}},
        "required": ["why"],
    },
)

CLAUDE_CODE_SPEC = ToolSpec(
    name="claude_code",
    description=(
        "Give Claude Code a coding job in a folder of your workspace; it runs as a background job and edits files "
        "and runs commands there itself. Write the full task: the user's own words, plus what you already know "
        "(the files, the errors, how to check the work). Follow it with job_status until it finishes, then tell the "
        "user what changed and what it ran. Needs connect_claude_code first."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "task": {"type": "string", "description": f"The whole task, up to {CLAUDE_TASK_MAX_CHARS} characters."},
            "folder": {"type": "string", "description": (
                "The folder inside your workspace to work in, such as site or apps/shop (made if missing).")},
        },
        "required": ["task", "folder"],
    },
)

STATUS_SPEC = ToolSpec(
    name="claude_code_status",
    description="See whether Claude Code is installed in your workspace and signed in.",
    input_schema={"type": "object", "properties": {}},
)

SIGN_OUT_SPEC = ToolSpec(
    name="sign_out_claude_code",
    description=(
        "Ask the user to sign Claude Code out and remove it from your workspace. Use it only when the user asks. "
        "Your files stay, but every background job in your workspace stops. Nothing changes until they say Allow."
    ),
    input_schema={"type": "object", "properties": {}},
)

TECHNICIAN_TOOL_DEFS: tuple[ToolDef, ...] = (
    ToolDef(CONNECT_SPEC, "write_change", asks_always=True),
    ToolDef(CLAUDE_CODE_SPEC, "write_create", sandbox=True, sandbox_asks_when_tainted=True),
    ToolDef(STATUS_SPEC, "read"),
    ToolDef(SIGN_OUT_SPEC, "write_change", asks_always=True),
)
