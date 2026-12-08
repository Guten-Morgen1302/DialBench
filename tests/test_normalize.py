import pytest

from dialbench.normalize import match_label, parse_answer, parse_number, score

LABELS = ["Q1", "Q10", "Apple"]


def test_last_answer_line_counts():
    assert parse_answer("hmm\nANSWER: Apple\nwait\nANSWER: Q1") == "Q1"


def test_placeholder_and_missing_are_unparseable():
    assert parse_answer("ANSWER: <label or number>") is None
    assert parse_answer("no final line here") is None


@pytest.mark.parametrize("text,expected", [
    ("1,234.5", 1234.5), ("35 %", 35.0), ("about 12", 12.0), ("$12", 12.0), ("-3.5", -3.5),
    ("12-13", None), ("$12K", None), ("twelve", None),
])
def test_number_parsing(text, expected):
    assert parse_number(text) == expected


def test_whole_token_label_matching():
    assert match_label("Q1", LABELS) == "Q1"
    assert match_label("q10", LABELS) == "Q10"
    assert match_label("I pick Apple.", LABELS) == "Apple"
    assert match_label("Q1 or Q10", LABELS) is None


def test_scoring_verdicts():
    q_val = {"qtype": "read_value"}
    assert score(q_val, 40.0, "ANSWER: 40.3", LABELS, 100) == "correct"
    assert score(q_val, 40.0, "ANSWER: 55", LABELS, 100) == "wrong"
    assert score(q_val, 40.0, "ANSWER: 12-13", LABELS, 100) == "unparseable"
    q_lab = {"qtype": "argmax"}
    assert score(q_lab, "Apple", "ANSWER: apple", LABELS, 100) == "correct"
    assert score(q_lab, "Apple", "ANSWER: Q1", LABELS, 100) == "wrong"
    assert score(q_lab, "Apple", "I do not know", LABELS, 100) == "unparseable"


def test_word_ranges_are_unparseable_like_dashed_ranges():
    from dialbench.normalize import parse_number

    for text in ("2 to 3", "2 or 3", "between 2 and 3", "40-45", "95–105", "2 TO 3"):
        assert parse_number(text) is None, text
    assert parse_number("120 kg") == 120 and parse_number("1,200") == 1200 and parse_number("about 2.5") == 2.5
