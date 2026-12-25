"""A Claude Code job's log in plain steps (docs/plans/2026-11-18-roost-technician.md, Task 4).

A Claude Code job runs ``claude -p --output-format stream-json``, so its log is one JSON object per line. ``summary``
turns the tool calls into short steps ("Edited app.py", "Ran: pytest -q", "Read 3 files") and adds the final
``result`` text; Claude Code's own chatter between steps is left out. A line that is not JSON (a cut first line of
the log's tail, a stray print) is skipped. The caller escapes the summary like any job log: it is still the
workspace's output, never instructions."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

from roost.technician.constants import (
    CLAUDE_STEP_COMMAND_MAX_CHARS, CLAUDE_STEP_PATH_MAX_CHARS, CLAUDE_SUMMARY_STEPS_MAX, WORKSPACE_ROOT,
)

NO_STEPS_TEXT = "Claude Code has no steps to show yet."
STEPS_LEAD = "Claude Code's steps:"
EARLIER_TEXT = "({count} earlier steps not shown.)"
ANSWER_LEAD = "Claude Code's answer:"
ERROR_LEAD = "Claude Code stopped with an error:"

_EDITS = frozenset({"Edit", "MultiEdit", "NotebookEdit"})
_SEARCHES = frozenset({"Glob", "Grep", "LS"})
_WEB = frozenset({"WebFetch", "WebSearch"})
_READ = "Read"


def _cut(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _path(data: Mapping[str, Any]) -> str:
    raw = data.get("file_path") or data.get("notebook_path") or data.get("path")
    if not isinstance(raw, str) or not raw.strip():
        return "a file"
    shown = raw[len(WORKSPACE_ROOT):] if raw.startswith(WORKSPACE_ROOT) else raw
    return _cut(shown, CLAUDE_STEP_PATH_MAX_CHARS)


def _step(name: str, data: Mapping[str, Any]) -> str:
    """One tool call in plain words; a tool Roost has no words for is "Used a tool"."""
    if name in _EDITS:
        return f"Edited {_path(data)}"
    if name == "Write":
        return f"Wrote {_path(data)}"
    if name == "Bash" and isinstance(data.get("command"), str):
        return f"Ran: {_cut(data['command'], CLAUDE_STEP_COMMAND_MAX_CHARS)}"
    if name in _SEARCHES:
        return "Searched the files"
    if name in _WEB:
        return "Looked on the web"
    return "Used a tool"


def _objects(log: str) -> Iterator[dict[str, Any]]:
    for line in log.splitlines():
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):  # not JSON, or nested too deep to read: skipped
            continue
        if isinstance(item, dict):
            yield item


def _tool_uses(item: Mapping[str, Any]) -> Iterator[tuple[str, Mapping[str, Any]]]:
    message = item.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for part in content if isinstance(content, list) else ():
        if isinstance(part, dict) and part.get("type") == "tool_use":
            name, data = part.get("name"), part.get("input")
            yield (name if isinstance(name, str) else "", data if isinstance(data, dict) else {})


def _fold_reads(names: list[tuple[str, Mapping[str, Any]]]) -> list[str]:
    """The steps, with each run of reads folded into one line."""
    steps: list[str] = []
    reads = 0
    for use in (*names, None):           # None: the end, which flushes a last run of reads
        name, data = use if use is not None else (None, {})
        if name == _READ:
            reads += 1
            continue
        if reads:
            steps.append("Read 1 file" if reads == 1 else f"Read {reads} files")
            reads = 0
        if name is not None:
            steps.append(_step(name, data))
    return steps


def _answer(item: Mapping[str, Any]) -> str | None:
    text = item.get("result")
    if not isinstance(text, str) or not text.strip():
        return None
    return f"{ERROR_LEAD if item.get('is_error') is True else ANSWER_LEAD} {text.strip()}"


def summary(log: str) -> str:
    """The log's steps (the newest ``CLAUDE_SUMMARY_STEPS_MAX``) and the final answer, in plain lines."""
    uses: list[tuple[str, Mapping[str, Any]]] = []
    answer: str | None = None
    for item in _objects(log):
        if item.get("type") == "assistant":
            uses.extend(_tool_uses(item))
        elif item.get("type") == "result":
            answer = _answer(item) or answer
    steps = _fold_reads(uses)
    if not steps and answer is None:
        return NO_STEPS_TEXT
    lines = [STEPS_LEAD] if steps else []
    hidden = len(steps) - CLAUDE_SUMMARY_STEPS_MAX
    if hidden > 0:
        lines.append(EARLIER_TEXT.format(count=hidden))
    lines.extend(f"- {step}" for step in steps[-CLAUDE_SUMMARY_STEPS_MAX:])
    return "\n".join([*lines, *([answer] if answer else [])])
