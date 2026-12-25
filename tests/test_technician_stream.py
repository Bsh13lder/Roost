"""A Claude Code job's stream-json log as plain steps (docs/plans/2026-11-18-roost-technician.md, Task 4): what it
edited, what it ran, how many files it read, and its final answer. A line that is not JSON is skipped."""

from __future__ import annotations

import json

from roost.programs.jobs import _job_text
from roost.technician import stream
from roost.technician.constants import CLAUDE_STEP_COMMAND_MAX_CHARS, CLAUDE_SUMMARY_STEPS_MAX


def _assistant(*uses: tuple[str, dict]) -> str:
    content = [{"type": "text", "text": "Working on it."},
               *({"type": "tool_use", "id": f"t{n}", "name": name, "input": data} for n, (name, data) in enumerate(uses))]
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": content}})


FIXTURE = "\n".join((
    json.dumps({"type": "system", "subtype": "init", "cwd": "/workspace/site", "tools": ["Bash", "Edit"]}),
    _assistant(("Read", {"file_path": "/workspace/site/app.py"}), ("Read", {"file_path": "/workspace/site/t.py"})),
    _assistant(("Read", {"file_path": "/workspace/site/README.md"})),
    _assistant(("Edit", {"file_path": "/workspace/site/app.py", "old_string": "a", "new_string": "b"})),
    _assistant(("Bash", {"command": "pytest -q"})),
    json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "Fixed the bug; 4 tests pass."}),
))


def _steps(text: str) -> list[str]:
    return [line[2:] for line in text.splitlines() if line.startswith("- ")]


def test_summary_turns_stream_json_into_steps():
    text = stream.summary(FIXTURE)
    assert _steps(text) == ["Read 3 files", "Edited site/app.py", "Ran: pytest -q"]
    assert "Fixed the bug; 4 tests pass." in text
    assert "Working on it" not in text and "old_string" not in text


def test_summary_skips_garbage_lines():
    garbage = "\n".join(("not json at all", '{"broken": ', "[1, 2]", '"just a string"', "",
                         json.dumps({"type": "assistant", "message": "not a dict"}),
                         json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}),
                         _assistant(("Write", {"file_path": "/workspace/notes.md", "content": "x"}))))
    assert _steps(stream.summary(garbage)) == ["Used a tool", "Wrote notes.md"]


def test_summary_of_nothing_says_so():
    assert stream.summary("") == stream.NO_STEPS_TEXT
    assert stream.summary("garbage\nmore garbage") == stream.NO_STEPS_TEXT


def test_a_long_command_is_cut_and_flattened():
    text = stream.summary(_assistant(("Bash", {"command": "echo " + "x" * 200 + "\nrm -rf build"})))
    line = _steps(text)[0]
    assert line.startswith("Ran: echo ") and "\n" not in line
    assert len(line) == len("Ran: ") + CLAUDE_STEP_COMMAND_MAX_CHARS and line.endswith("…")


def test_other_tools_get_plain_words_and_an_error_result_says_so():
    log = "\n".join((
        _assistant(("Grep", {"pattern": "TODO"}), ("Glob", {"pattern": "*.py"})),
        _assistant(("WebSearch", {"query": "fastapi"}), ("TodoWrite", {"todos": []})),
        json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "Ran out of turns."}),
    ))
    text = stream.summary(log)
    assert _steps(text) == ["Searched the files", "Searched the files", "Looked on the web", "Used a tool"]
    assert stream.ERROR_LEAD in text and "Ran out of turns." in text


def test_only_the_newest_steps_are_kept():
    log = "\n".join(_assistant(("Bash", {"command": f"step {n}"})) for n in range(CLAUDE_SUMMARY_STEPS_MAX + 5))
    text = stream.summary(log)
    steps = _steps(text)
    assert len(steps) == CLAUDE_SUMMARY_STEPS_MAX and steps[-1] == f"Ran: step {CLAUDE_SUMMARY_STEPS_MAX + 4}"
    assert "5 earlier steps" in text


def test_job_status_shows_a_coder_jobs_log_as_steps_and_escapes_it():
    log = "\n".join((_assistant(("Bash", {"command": "echo <b>hi</b>"})), FIXTURE))
    job = {"id": "j2", "command": "claude -p …", "running": False, "exit_code": 0, "log": log, "user": "coder"}
    text = _job_text(job, with_log=True)
    assert "Claude Code" in text and "Ran: echo &lt;b&gt;hi&lt;/b&gt;" in text and '"type"' not in text
    plain = _job_text({**job, "user": "desk"}, with_log=True)
    assert "&quot;type&quot;" in plain and "Ran:" not in plain


def test_a_deeply_nested_line_is_skipped_not_a_crash():
    deep = '{"a":' * 1_000_000 + "1" + "}" * 1_000_000  # past the parser's depth limit
    log = deep + "\n" + json.dumps({"type": "result", "result": "Done."})
    assert stream.summary(log).endswith("Done.")
