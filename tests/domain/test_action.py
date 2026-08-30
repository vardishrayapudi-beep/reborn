from dataclasses import FrozenInstanceError

import pytest

from reborn.domain.action import (
    ClickAction,
    ClickElementAction,
    ElementSelector,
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


# ----------------------------------------------------------------------
# ElementSelector
# ----------------------------------------------------------------------


def test_element_selector_accepts_single_criterion():
    selector = ElementSelector(automation_id="view_1012")
    assert selector.automation_id == "view_1012"
    assert selector.name is None


def test_element_selector_accepts_multiple_criteria():
    selector = ElementSelector(
        control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"
    )
    assert selector.control_type == "Edit"
    assert selector.automation_id == "view_1012"
    assert selector.class_name == "OmniboxViewViews"


def test_element_selector_rejects_empty_criteria():
    with pytest.raises(ValueError):
        ElementSelector()


def test_element_selector_is_immutable():
    selector = ElementSelector(automation_id="view_1012")
    with pytest.raises(FrozenInstanceError):
        selector.automation_id = "other"


# ----------------------------------------------------------------------
# ClickElementAction / TypeIntoElementAction with a structured selector
# ----------------------------------------------------------------------


def test_click_element_action_accepts_selector_only():
    # No element name at all — the entire point of this phase: a
    # structured selector alone must be sufficient to build a valid
    # action, since a visible name may not exist or may be unstable.
    selector = ElementSelector(control_type="Edit", automation_id="view_1012")
    action = ClickElementAction(selector=selector)
    assert action.element == ""
    assert action.selector == selector


def test_click_element_action_accepts_both_element_and_selector():
    selector = ElementSelector(automation_id="view_1012")
    action = ClickElementAction(element="Address bar", selector=selector)
    assert action.element == "Address bar"
    assert action.selector == selector


def test_click_element_action_requires_element_or_selector():
    with pytest.raises(ValueError):
        ClickElementAction()


def test_click_element_action_whitespace_element_with_no_selector_still_rejected():
    with pytest.raises(ValueError):
        ClickElementAction(element="   ")


def test_type_into_element_action_accepts_selector_only():
    selector = ElementSelector(
        control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"
    )
    action = TypeIntoElementAction(selector=selector, text="https://google.com")
    assert action.element == ""
    assert action.selector == selector
    assert action.text == "https://google.com"


def test_type_into_element_action_requires_element_or_selector():
    with pytest.raises(ValueError):
        TypeIntoElementAction(text="https://google.com")


def test_type_into_element_action_still_requires_text_even_with_selector():
    with pytest.raises(ValueError):
        TypeIntoElementAction(selector=ElementSelector(automation_id="view_1012"), text="")


def test_type_into_element_action_positional_backward_compatibility():
    # The exact original call shape must keep working unchanged.
    action = TypeIntoElementAction("Search", "hello")
    assert action.element == "Search"
    assert action.text == "hello"
    assert action.selector is None
