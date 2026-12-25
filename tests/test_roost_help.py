"""Private names, task 8: roost_help answers from the user guide, never taints, and sits in the help group."""

from __future__ import annotations

from roost.constants import ROOST_HELP_MAX_CHARS
from roost.help.guide import (
    BAD_HELP_TEXT, CONTENTS_LEAD, GUIDE_PATH, NO_GUIDE_TEXT, ROOST_HELP, answer_from, roost_help, split_sections,
)
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import CORE_TOOLS, TOOL_GROUPS, group_of, groups_in_text

_SECTIONS = (
    ("Alpha", "## Alpha\nPaint the fence blue."),
    ("Beta", "## Beta\nKettles boil water."),
)


def test_the_guide_is_where_the_package_looks_and_in_the_image_layout():
    assert GUIDE_PATH.is_file()
    assert GUIDE_PATH.parent.name == "docs" and GUIDE_PATH.parents[1].joinpath("roost", "help").is_dir()


def test_hiding_a_customers_name_finds_private_names():
    text = roost_help({"question": "how do I hide a customer's name"})
    assert text.startswith("## Private names")
    assert "What was hidden" in text and len(text) <= ROOST_HELP_MAX_CHARS


def test_an_unknown_question_lists_the_contents():
    text = roost_help({"question": "zzzz qqqq"})
    assert text.startswith(CONTENTS_LEAD)
    assert "- Private names" in text


def test_a_bad_call_is_refused_and_a_missing_guide_says_so():
    assert roost_help({}) == BAD_HELP_TEXT
    assert roost_help({"question": ""}) == BAD_HELP_TEXT
    assert roost_help({"question": "x", "extra": 1}) == BAD_HELP_TEXT
    assert answer_from((), "anything") == NO_GUIDE_TEXT


def test_at_most_three_sections_best_first():
    words = ("kettle", "water", "steam", "lid", "handle", "spout")
    many = tuple((f"S{i}", f"## S{i}\n" + " ".join(words[: i + 1])) for i in range(6))
    text = answer_from(many, "kettle water steam lid handle spout")
    assert text.count("## S") == 3 and text.index("## S5") < text.index("## S4") < text.index("## S3")
    assert answer_from(_SECTIONS, "boiling kettles").startswith("## Beta")


def test_a_long_answer_is_cut_to_the_cap():
    big = (("Big", "## Big\nkettle " + "x" * (ROOST_HELP_MAX_CHARS * 2)),)
    assert len(answer_from(big, "kettle")) == ROOST_HELP_MAX_CHARS


def test_split_sections_drops_the_preamble():
    assert split_sections("intro\n## A\nx\n## B\ny") == (("A", "## A\nx"), ("B", "## B\ny"))


def test_it_is_a_read_in_the_help_group_and_not_core():
    assert CATALOG[ROOST_HELP].kind == "read"
    assert ROOST_HELP not in CORE_TOOLS and group_of(ROOST_HELP) == "help"
    assert "help" in TOOL_GROUPS
    assert "help" in groups_in_text("How do I change Settings?") and "help" not in groups_in_text("add a task")


def test_an_everyday_spanish_como_does_not_load_the_help_group():
    assert "help" not in groups_in_text("¿Cómo estás? Busca vuelos como el de ayer")
    assert "help" in groups_in_text("¿Dónde están los ajustes?")
    assert "help" in groups_in_text("Abre la configuración de Roost")
    assert "help" in groups_in_text("cambia la configuracion")


async def test_a_run_calls_roost_help_and_stays_clean():
    from roost.config import load_config
    from roost.db.connection import init_db
    from roost.gateway.auth import register_user
    from roost.llm.types import ToolCallRequested, TurnDone
    from team_helpers import make_bot, make_rig, say, send, team_model, wait_idle

    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Scout", "helps out")
    call = ToolCallRequested(id="h1", name=ROOST_HELP, arguments={"question": "how do I hide a name"})
    rig = make_rig(cfg, team_model({"Scout": [[call, TurnDone("tool_use")], say("Done.")]}))
    thread = await rig.talk.create_thread(user.id, bot.id)
    await send(rig, user.id, bot.id, thread.id, "How do I hide a name in Roost settings?")
    await wait_idle(rig.runner)
    requests = [r for r in rig.model.requests if r.agent == "Scout"]
    assert ROOST_HELP in {spec.name for spec in requests[0].tools}   # "roost" and "settings" loaded the help group
    assert "## Private names" in [t.text for t in requests[1].turns if t.role == "tool"][-1]
    messages = await rig.talk.list_messages(user.id, thread.id)
    assert not [m for m in messages if m.role == "bot" and m.kind == "text"][-1].tainted
