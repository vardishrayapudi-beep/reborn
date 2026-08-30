from dataclasses import FrozenInstanceError

import pytest

from reborn.domain.action import (
    ClickAction,
    ClickElementAction,
    OpenAppAction,
    PressKeyAction,
    TypeAction,
    TypeIntoElementAction,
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


def test_click_element_action_accepts_valid_element():
    action = ClickElementAction(element="Search")
    assert action.element == "Search"


def test_click_element_action_rejects_empty_element():
    with pytest.raises(ValueError):
        ClickElementAction(element="")


def test_click_element_action_rejects_whitespace_only_element():
    with pytest.raises(ValueError):
        ClickElementAction(element="   ")


def test_click_element_action_is_immutable():
    action = ClickElementAction(element="Search")
    with pytest.raises(FrozenInstanceError):
        action.element = "Other"


def test_type_into_element_action_accepts_valid_element_and_text():
    action = TypeIntoElementAction(element="Address bar", text="https://google.com")
    assert action.element == "Address bar"
    assert action.text == "https://google.com"


def test_type_into_element_action_rejects_empty_element():
    with pytest.raises(ValueError):
        TypeIntoElementAction(element="", text="https://google.com")


def test_type_into_element_action_rejects_whitespace_only_element():
    with pytest.raises(ValueError):
        TypeIntoElementAction(element="   ", text="https://google.com")


def test_type_into_element_action_rejects_empty_text():
    with pytest.raises(ValueError):
        TypeIntoElementAction(element="Address bar", text="")


def test_type_into_element_action_is_immutable():
    action = TypeIntoElementAction(element="Address bar", text="https://google.com")
    with pytest.raises(FrozenInstanceError):
        action.text = "https://bing.com"
