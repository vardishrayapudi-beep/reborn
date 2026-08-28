from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from reborn.domain.world_state import WorldState
from reborn.services.perception import Perception


def test_observe_returns_world_state_with_screenshot_and_active_window():
    perception = Perception()

    fake_raw = MagicMock(size=(1920, 1080), rgb=b"\x00" * (1920 * 1080 * 3), width=1920, height=1080)
    mock_sct = MagicMock()
    mock_sct.__enter__.return_value = mock_sct
    mock_sct.monitors = [{"left": 0, "top": 0, "width": 1920, "height": 1080}]
    mock_sct.grab.return_value = fake_raw

    with patch("reborn.services.perception.mss.mss", return_value=mock_sct), \
         patch("reborn.services.perception.win32gui.GetForegroundWindow", return_value=123), \
         patch("reborn.services.perception.win32gui.GetWindowText", return_value="Notepad"), \
         patch("reborn.services.perception.win32process.GetWindowThreadProcessId", return_value=(0, 456)), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "notepad.exe"
        result = perception.observe()

    assert isinstance(result, WorldState)
    assert isinstance(result.captured_at, datetime)
    assert result.screenshot.width == 1920
    assert result.active_window.title == "Notepad"
    assert result.active_window.process_name == "notepad.exe"


def test_capture_screen_raises_runtime_error_on_failure():
    perception = Perception()
    with patch("reborn.services.perception.mss.mss", side_effect=Exception("boom")):
        with pytest.raises(RuntimeError):
            perception._capture_screen()


def test_get_active_window_returns_none_when_no_foreground_window():
    perception = Perception()
    with patch("reborn.services.perception.win32gui.GetForegroundWindow", return_value=0):
        assert perception._get_active_window() is None


def test_get_active_window_returns_none_on_exception():
    perception = Perception()
    with patch(
        "reborn.services.perception.win32gui.GetForegroundWindow",
        side_effect=Exception("boom"),
    ):
        assert perception._get_active_window() is None
