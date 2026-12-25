"""Markdown or HTML as one line of plain words, for the chat list's previews."""

from roost.talk.plain_text import plain_text


def test_drops_emphasis_code_marks_headings_quotes_and_bullets():
    assert plain_text("## Plan **Done.** and __also__ *really* _new_ ~~old~~ `npm test`") == (
        "Plan Done. and also really new old npm test")
    assert plain_text("> Quoted line") == "Quoted line"
    assert plain_text("- one\n* two\n+ three\n1. four\n2) five") == "one two three four five"
    assert plain_text("- [ ] open\n- [x] done") == "open done"


def test_keeps_a_link_or_wikilink_as_its_words():
    assert plain_text("See [the docs](https://docs.example/x) and ![a cat](cat.png).") == "See the docs and a cat."
    assert plain_text("Open [[Garden plan]] or [[Garden plan|my garden]].") == "Open Garden plan or my garden."


def test_removes_html_tags_and_decodes_the_common_entities():
    assert plain_text("<p>Hello <b>there</b></p><br/>friend") == "Hello there friend"
    assert plain_text("Tom &amp; Jerry &lt;3 &quot;hi&quot; it&#39;s&nbsp;fine") == "Tom & Jerry <3 \"hi\" it's fine"
    assert plain_text("&amp;lt;b&amp;gt;") == "&lt;b&gt;"
    assert plain_text("a &lt;b&gt; tag") == "a <b> tag"


def test_drops_code_fences_rules_and_table_walls():
    assert plain_text("```py\nprint(1)\n```") == "print(1)"
    assert plain_text("Week\n\n---\n| Day | Task |\n| --- | :---: |\n| Mon | Dentist |") == "Week Day Task Mon Dentist"


def test_collapses_whitespace_and_leaves_ordinary_punctuation_alone():
    assert plain_text("  a\n\n  b\t c  ") == "a b c"
    assert plain_text("") == ""
    plain = "2 * 3 = 6, 2*3, snake_case_name, rated 5 *, a_b"
    assert plain_text(plain) == plain
    assert plain_text("Price: 3 - 4 EUR #1 in town > 2 < 5") == "Price: 3 - 4 EUR #1 in town > 2 < 5"
    assert plain_text("**Cut off before the end") == "Cut off before the end"


def test_keeps_an_escaped_mark_as_the_mark_itself():
    assert plain_text(r"5 \* 3, \_id\_, \[not a link\](x), \# no heading, a\\b") == (
        r"5 * 3, _id_, [not a link](x), # no heading, a\b")
    assert plain_text(r"\*\*not bold\*\*") == "**not bold**"
