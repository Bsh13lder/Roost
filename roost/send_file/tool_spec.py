"""send_file's tool spec, apart from its handler so the tool catalog imports nothing heavy."""

from __future__ import annotations

from roost.llm.types import ToolSpec
from roost.talk.tool_def import ToolDef

SEND_FILE = "send_file"

SEND_FILE_SPEC = ToolSpec(
    name=SEND_FILE,
    description=(
        "Send the user a file you made, in this chat: one from your workspace (path) or a PDF on the Board (document). "
        "It then has a number in the chat's file list, so upload_file can attach it on a website (to send a PDF to "
        "someone in WhatsApp: make it, send_file, then upload_file)."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "A file in your workspace, such as pdf/letter.pdf."},
            "document": {"type": "string", "description": "Or a PDF on the Board: its title or id."},
            "name": {"type": "string", "description": "Optional: the name the user sees, like letter.pdf."},
        },
    },
)

# It only shows the user something in their own chat, so no mode asks first and web content doesn't stop it; what
# leaves the chat (upload_file) has its own card.
SEND_FILE_TOOL_DEFS: tuple[ToolDef, ...] = (
    ToolDef(SEND_FILE_SPEC, "write_create", allowed_when_tainted=True, no_ask=True),)
