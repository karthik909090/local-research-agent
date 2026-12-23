"""The citation checker and the reply parser."""

import pytest

from research_agent.citations import check_answer, split_sentences
from research_agent.parsing import parse

PAGES = {
    1: "Basil needs six to eight hours of direct sunlight. Water it every 2 days in summer.",
    2: "Basil can manage with 4 hours of sunlight. Mint spreads quickly through 1,500 gardens.",
}


def problem(text):
    return check_answer(text, PAGES).sentences[0].problem


@pytest.mark.parametrize("text", [
    "Basil needs 6-8 hours of sunlight [1].",
    "Basil needs six hours of sunlight. [1]",
    "**Basil** needs direct sunlight (Source 1).",
    "Basil needs sunlight [1, 2].",
    "Mint spreads through 1500 gardens [2].",
    "Sources disagree: basil needs 6 hours of sunlight [1], or 4 hours [2].",
])
def test_good_sentences_pass(text):
    assert check_answer(text, PAGES).ok


@pytest.mark.parametrize("text, reason", [
    ("Basil needs sunlight.", "no source"),
    ("Basil needs sunlight [3].", "[3] was not opened"),
    ("Basil needs sunlight [1][3].", "[3] was not opened"),
    ("Basil needs 12 hours of sunlight [1].", "number 12"),
    ("Parrots enjoy listening to classical music [1].", "wording"),
    ("Sources disagree: basil needs 6 hours of sunlight [1].", "two sources"),
    ("Sources disagree: basil needs 4 hours of sunlight [1], or 6 hours [2].", "number 4"),
])
def test_bad_sentences_fail(text, reason):
    assert reason in problem(text)


def test_words_scattered_over_a_page_are_not_enough():
    page = "Too much water harms roots. " + "Tomatoes enjoy company. " * 60 + "Mold ruins bread and fungus."
    check = check_answer("Overwatering causes mold and fungus around roots [1].", {1: page})
    assert "no passage" in check.sentences[0].problem
    page = "Overwatering harms roots, and mold or fungus follows."
    assert check_answer("Overwatering causes mold and fungus around roots [1].", {1: page}).ok


def test_one_citation_does_not_cover_two_sentences():
    check = check_answer("Basil needs sunlight. Water it every 2 days [1].", PAGES)
    assert [bool(s.problem) for s in check.sentences] == [True, False]
    assert not check.ok


def test_not_confirmed_lines_are_kept_apart():
    check = check_answer("Basil needs sunlight [1].\nNot confirmed: the best soil type.", PAGES)
    assert check.ok and check.unconfirmed == ["the best soil type."]


def test_an_answer_with_no_citations_never_passes():
    assert not check_answer("Not confirmed: anything at all.", PAGES).ok
    assert not check_answer("", PAGES).ok


def test_a_source_list_written_by_the_model_is_ignored():
    check = check_answer("Basil needs sunlight [1].\n\nSources:\n[1] Invented Book, 1999", PAGES)
    assert check.ok and len(check.sentences) == 1


def test_splitting_lists_and_short_forms():
    text = "1. Use a pot, e.g. Clay ones [1].\n- Water it [1]. Feed it [2]."
    assert [s for _, s in split_sentences(text)] == [
        "Use a pot, e.g. Clay ones [1].", "Water it [1].", "Feed it [2].",
    ]


@pytest.mark.parametrize("reply, kind, tool, value", [
    ('TOOL: web_search\nARGS: {"query": "basil care"}', "tool", "web_search", "basil care"),
    ('**TOOL:** `web_search`\n**ARGS:** {"query": "basil"}', "tool", "web_search", "basil"),
    ('TOOL: read_full_page("R2")', "tool", "read_full_page", "R2"),
    ('TOOL: web_search\nARGS: {"query": "a b"}\nFINAL_ANSWER: x [1]', "tool", "web_search", "a b"),
    ("**FINAL_ANSWER:** Water it [1].", "answer", "", "Water it [1]."),
    ("Water it well [1].", "answer", "", "Water it well [1]."),
    ("TOOL: web_search", "unclear", "web_search", ""),
    ("I am not sure.", "unclear", "", ""),
])
def test_reading_replies(reply, kind, tool, value):
    action = parse(reply)
    assert (action.kind, action.tool, action.value) == (kind, tool, value)
