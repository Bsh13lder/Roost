"""fetch_file's tool spec, apart from its handler so the tool catalog imports nothing heavy."""

from __future__ import annotations

from roost.llm.types import ToolSpec
from roost.talk.tool_def import ToolDef

FETCH_FILE = "fetch_file"

FETCH_FILE_SPEC = ToolSpec(
    name=FETCH_FILE,
    description=(
        "Download one file from a link and send it to the user in this chat. Only when the user asked for the "
        "file. Not for reading a page (use fetch_text)."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The file's own link (http or https)."},
            "name": {"type": "string",
                     "description": "Optional: the file's name, like invoice-march.pdf (else the link's last part)."},
        },
        "required": ["url"],
    },
)

FETCH_FILE_TOOL_DEFS: tuple[ToolDef, ...] = (ToolDef(FETCH_FILE_SPEC, "write_create", asks_always=True),)
