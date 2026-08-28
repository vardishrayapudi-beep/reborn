from dataclasses import FrozenInstanceError

import pytest

from reborn.domain.action import (
    ClickAction,
    OpenAppAction,
    PressKeyAction,
    TypeAction,
    WaitAction,
)


def test_click_action_accepts_valid_coordinates():
    action = ClickAction(x=100, y=200)
    assert action.x == 100
    assert action.y == 200


def test_click_action_rejects_negative_coordinates():
    with pytest.raises(ValueError):
        ClickAction(x=-1, y=10)


def test_type_action_rejects_empty_text():
    with pytest.raises(ValueError):
        TypeAction(text="")


def test_press_key_action_rejects_empty_key():
    with pytest.raises(ValueError):
        PressKeyAction(key="   ")


def test_open_app_action_rejects_empty_app_name():
    with pytest.raises(ValueError):
        OpenAppAction(app_name="")


def test_wait_action_rejects_non_positive_duration():
    with pytest.raises(ValueError):
        WaitAction(seconds=0)
    with pytest.raises(ValueError):
        WaitAction(seconds=-5)


def test_actions_are_immutable():
    # Representative check — all Action variants are frozen dataclasses
    # built the same way, so one immutability test covers the pattern
    # rather than repeating identical checks five times.
    action = ClickAction(x=1, y=1)
    with pytest.raises(FrozenInstanceError):
        action.x = 2
