from dataclasses import FrozenInstanceError

import pytest

from reborn.domain.goal import Goal


def test_goal_rejects_empty_objective():
    with pytest.raises(ValueError):
        Goal(objective="")


def test_goal_rejects_whitespace_only_objective():
    with pytest.raises(ValueError):
        Goal(objective="   ")


def test_goal_accepts_valid_objective():
    goal = Goal(objective="Open Chrome and search for flights to Tokyo")
    assert goal.objective == "Open Chrome and search for flights to Tokyo"


def test_goal_is_immutable():
    goal = Goal(objective="Open Chrome")
    with pytest.raises(FrozenInstanceError):
        goal.objective = "Something else"
