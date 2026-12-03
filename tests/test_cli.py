import pytest

from reborn.cli import parse_goal


def never_prompt(_: str) -> str:
    raise AssertionError("should not prompt when arguments are given")


def test_single_quoted_argument_becomes_goal():
    assert parse_goal(["Open Notepad"], prompt=never_prompt).objective == "Open Notepad"


def test_multiple_arguments_are_joined_with_spaces():
    assert parse_goal(["Open", "Notepad"], prompt=never_prompt).objective == "Open Notepad"


def test_prompts_when_no_arguments_given():
    goal = parse_goal([], prompt=lambda _: "  Open Calculator  ")
    assert goal.objective == "Open Calculator"


def test_blank_arguments_fall_back_to_prompt():
    assert parse_goal(["  "], prompt=lambda _: "Open Paint").objective == "Open Paint"


def test_empty_answer_raises_value_error():
    with pytest.raises(ValueError):
        parse_goal([], prompt=lambda _: "   ")
