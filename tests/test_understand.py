import pytest

from agent.understand import choice_in, number_in, yes_or_no


@pytest.mark.parametrize("said, expected", [
    ("yes", True), ("Yeah sure.", True), ("ok go ahead", True), ("yes please", True),
    ("no", False), ("nope", False), ("no, don't", False), ("cancel", False), ("not now please", False),
    ("hmm", None), ("", None),
])
def test_yes_or_no(said, expected):
    assert yes_or_no(said) is expected


@pytest.mark.parametrize("said, expected", [
    ("3", 2), ("number three", 2), ("the third one", 2), ("three.", 2), ("option 2", 1),
    ("number for", 3), ("two", 1), ("last", 4), ("the last one", 4),
    ("seven", None), ("open it", None), ("go to backend", None),   # "to" isn't 2 in a sentence
])
def test_number_in(said, expected):
    assert number_in(said, 5) == expected


def test_choice_in_numbers_then_words():
    options = ["📂 Open this folder in File Explorer", "🖥 Open a terminal here", "backend\\", "webApp\\"]
    assert choice_in("number four", options) == 3
    assert choice_in("the backend one", options) == 2
    assert choice_in("terminal please", options) == 1
    assert choice_in("open", options) is None
