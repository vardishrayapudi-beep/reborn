from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from reborn.domain.world_state import ActiveWindow, Screenshot, UIElementState, WorldState


def make_screenshot() -> Screenshot:
    return Screenshot(image_bytes=b"fake-png-bytes", width=1920, height=1080)


def make_ui_element(name="Search", control_type="Button") -> UIElementState:
    return UIElementState(name=name, control_type=control_type, automation_id="", class_name="")


def test_world_state_holds_screenshot_and_active_window():
    screenshot = make_screenshot()
    active_window = ActiveWindow(title="Notepad", process_name="notepad.exe")
    state = WorldState(
        captured_at=datetime.now(timezone.utc),
        screenshot=screenshot,
        active_window=active_window,
    )
    assert state.screenshot is screenshot
    assert state.active_window is active_window


def test_world_state_active_window_is_optional():
    state = WorldState(captured_at=datetime.now(timezone.utc), screenshot=make_screenshot())
    assert state.active_window is None


def test_world_state_screenshot_is_optional():
    state = WorldState(captured_at=datetime.now(timezone.utc))
    assert state.screenshot is None


def test_world_state_ui_elements_defaults_to_empty_tuple():
    state = WorldState(captured_at=datetime.now(timezone.utc))
    assert state.ui_elements == ()


def test_world_state_holds_structured_ui_elements():
    elements = (make_ui_element(name="Search"), make_ui_element(name="Address bar", control_type="Edit"))
    state = WorldState(captured_at=datetime.now(timezone.utc), ui_elements=elements)
    assert state.ui_elements == elements


def test_world_state_valid_with_only_ui_elements_and_no_screenshot():
    # The whole point of making screenshot optional: a WorldState built
    # entirely from structured UI Automation data, with no screenshot
    # at all, must be a legitimate, fully-formed WorldState.
    state = WorldState(
        captured_at=datetime.now(timezone.utc),
        active_window=ActiveWindow(title="Chrome", process_name="chrome.exe"),
        ui_elements=(make_ui_element(),),
        screenshot=None,
    )
    assert state.screenshot is None
    assert len(state.ui_elements) == 1


def test_world_state_is_immutable():
    state = WorldState(captured_at=datetime.now(timezone.utc), screenshot=make_screenshot())
    with pytest.raises(FrozenInstanceError):
        state.active_window = ActiveWindow(title="x", process_name="y")


def test_ui_element_state_is_immutable():
    element = make_ui_element()
    with pytest.raises(FrozenInstanceError):
        element.name = "Other"


def test_screenshot_repr_does_not_leak_raw_bytes():
    screenshot = Screenshot(image_bytes=b"x" * 5000, width=100, height=100)
    repr_str = repr(screenshot)
    assert "x" * 5000 not in repr_str
    assert "5000 bytes" in repr_str
