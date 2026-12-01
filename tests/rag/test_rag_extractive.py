import re
from hypothesis import given, strategies as st
from plugins.rag.extractive import ExtractiveProvider, parse_sources

WORDS = ["leave", "days", "staff", "report", "breach", "policy", "within", "hours", "every", "year"]
sentence = st.lists(st.sampled_from(WORDS), min_size=3, max_size=8).map(lambda w: " ".join(w).capitalize() + ".")
source = st.lists(sentence, min_size=1, max_size=4).map(" ".join)


def build(sources, question):
    parts = [f"[S{i}] Title {i} (v1)\n{t}\n" for i, t in enumerate(sources, 1)]
    return "Answer only from the sources.\n\n" + "\n".join(parts) + f"\nQuestion: {question}\n"


@given(st.lists(source, min_size=1, max_size=4), st.lists(st.sampled_from(WORDS), min_size=1, max_size=4).map(" ".join), st.integers(1, 200))
def test_every_marker_written_exists_in_the_prompt(sources, question, max_tokens):
    prompt = build(sources, question)
    out = ExtractiveProvider("x").complete(prompt, max_tokens, 5)
    present = set(parse_sources(prompt))
    written = [int(n) for n in re.findall(r"\[S(\d+)\]", out.text)]
    assert written and set(written) <= present
    assert all(line.startswith("- ") and re.search(r"\[S\d+\]\.$", line) for line in out.text.splitlines())


def test_picks_the_sentence_that_matches_the_question():
    prompt = build(["Gifts above 100 USD must be declared. Lunch is at noon."], "gifts declared")
    assert "Gifts above 100 USD must be declared [S1]." in ExtractiveProvider("x").complete(prompt, 100, 5).text


def test_headings_are_not_quoted():
    prompt = "[S1] T (v1)\n# Heading words here\nPlain sentence about leave days.\n\nQuestion: leave\n"
    assert "Heading" not in ExtractiveProvider("x").complete(prompt, 100, 5).text


def test_no_sources_gives_a_plain_line_without_markers():
    assert ExtractiveProvider("x").complete("Question: hi\n", 50, 5).text == "No sources were provided."


def test_longer_budget_never_gives_a_shorter_answer():
    prompt = build(["Staff report a breach within 24 hours. Staff complete training every year. Staff declare gifts."], "staff")
    short = ExtractiveProvider("x").complete(prompt, 5, 5).text
    long = ExtractiveProvider("x").complete(prompt, 500, 5).text
    assert len(long) >= len(short) and short
