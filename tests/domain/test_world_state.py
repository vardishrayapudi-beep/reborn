from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from reborn.domain.world_state import ActiveWindow, Screenshot, WorldState


def make_screenshot() -> Screenshot:
    return Screenshot(image_bytes=b"fake-png-bytes", width=1920, height=1080)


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


def test_world_state_is_immutable():
    state = WorldState(captured_at=datetime.now(timezone.utc), screenshot=make_screenshot())
    with pytest.raises(FrozenInstanceError):
        state.active_window = ActiveWindow(title="x", process_name="y")


def test_screenshot_repr_does_not_leak_raw_bytes():
    screenshot = Screenshot(image_bytes=b"x" * 5000, width=100, height=100)
    repr_str = repr(screenshot)
    assert "x" * 5000 not in repr_str
    assert "5000 bytes" in repr_str
