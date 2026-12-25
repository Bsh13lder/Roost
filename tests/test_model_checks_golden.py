"""Golden inputs of the four model checks: the exact text each sends to its worker, so the reviewer-core rewrite
changes nothing."""

from __future__ import annotations

from roost.auto_review.check import ReviewFacts, check_input as review_input
from roost.create_check.check import CreateFacts, check_input as create_input
from roost.owner_words.check import OwnerFacts, check_input as owner_input
from roost.standing.check import ActFacts, check_input as standing_input


def test_check_input_is_unchanged_golden_standing():
    click = standing_input("Post <b>it</b>", ActFacts("x.com", "post", "Post & go", None))
    assert click == ("<instructions>Post &lt;b&gt;it&lt;/b&gt;</instructions>\n<host>x.com</host>\n"
                     "<action>post</action>\n<button>Post &amp; go</button>")
    typed = standing_input("Do it", ActFacts("x.com", "type", "Box", "a" * 250 + '"'))
    assert typed == ("<instructions>Do it</instructions>\n<host>x.com</host>\n<action>type</action>\n"
                     "<button>Box</button>\n<typed>" + "a" * 200 + "</typed>")


def test_check_input_is_unchanged_golden_owner_words():
    click = owner_input(OwnerFacts("send it <now>", "x.com", "send", "Send", None))
    assert click == ("<owner_words>send it &lt;now&gt;</owner_words>\n<host>x.com</host>\n<action>send</action>\n"
                     "<button>Send</button>")
    typed = owner_input(OwnerFacts("w" * 600, "x.com", "type", "Box", "b" * 450 + "'"))
    assert typed == ("<owner_words>" + "w" * 500 + "</owner_words>\n<host>x.com</host>\n<action>type</action>\n"
                     "<button>Box</button>\n<typed>" + "b" * 400 + "</typed>")


def test_check_input_is_unchanged_golden_auto_review():
    facts = ReviewFacts(request="ask <x>", host="h.com", title="T&", label="L" * 250,
                        visible_text="vis", kind="button", in_dialog="no", expect="e'x", commit="send")
    assert review_input(facts) == (
        "<owner_request>ask &lt;x&gt;</owner_request>\n<host>h.com</host>\n<title>T&amp;</title>\n"
        "<label>" + "L" * 200 + "</label>\n<visible_text>vis</visible_text>\n<kind>button</kind>\n"
        "<in_dialog>no</in_dialog>\n<expect>e&#x27;x</expect>\n<commit>send</commit>")
    tail = review_input(ReviewFacts("a" * 1000 + "END", "h", "t", "l", "v", "k", "d", "e"))
    assert tail.startswith("<owner_request>" + "a" * 797 + "END</owner_request>\n<host>h</host>\n")


def test_check_input_is_unchanged_golden_create_check():
    two = create_input(CreateFacts(("make a bot", "w" * 600), "N<", "J", "Do <it>", "R"))
    assert two == ("<owner_words>\n<message>make a bot</message>\n<message>" + "w" * 500 + "</message>\n</owner_words>\n"
                   "<name>N&lt;</name>\n<job>J</job>\n<role>R</role>\n<instructions>Do &lt;it&gt;</instructions>")
    one = create_input(CreateFacts(("only",), "N", "J", "I", "R"))
    assert one.startswith("<owner_words>\n<message>only</message>\n</owner_words>\n<name>N</name>")
