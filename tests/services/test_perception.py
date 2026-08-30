import sys
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from reborn.domain.world_state import WorldState
from reborn.services.perception import Perception
from reborn.services.ui_automation import ElementInfo, UIAutomationError


class FakeUIAutomation:
    """
    Minimal test double for UIAutomationService — duck-types only the
    two methods Perception actually calls (find_window,
    enumerate_elements). Avoids coupling perception tests to
    UIAutomationService's own internals/pywinauto; those are already
    covered by test_ui_automation.py.
    """

    def __init__(self, elements=None, window=object(), error=None):
        self._elements = elements if elements is not None else []
        self._window = window
        self._error = error
        self.find_window_calls: list[str] = []

    def find_window(self, title_contains: str):
        self.find_window_calls.append(title_contains)
        if self._error is not None:
            raise self._error
        return self._window

    def enumerate_elements(self, window):
        return self._elements


def install_fake_win32(monkeypatch, *, hwnd=123, title="Notepad", pid=456, fail=False):
    """
    Injects fake win32gui/win32process modules into sys.modules so
    that Perception._get_active_window's lazy `import win32gui` /
    `import win32process` resolve to these fakes instead of requiring
    the real pywin32 package — which isn't installable on this
    platform. This is the direct consequence of making those imports
    lazy (see perception.py's docstring on _get_active_window): the
    old `patch("reborn.services.perception.win32gui...")` approach
    only worked because the name was bound at module scope; a lazy,
    function-local import has no such module attribute to patch, so
    sys.modules injection is the correct place to intercept it.
    """
    fake_win32gui = SimpleNamespace()
    if fail:
        def _raise():
            raise RuntimeError("boom")

        fake_win32gui.GetForegroundWindow = _raise
    else:
        fake_win32gui.GetForegroundWindow = lambda: hwnd
    fake_win32gui.GetWindowText = lambda h: title

    fake_win32process = SimpleNamespace(GetWindowThreadProcessId=lambda h: (0, pid))

    monkeypatch.setitem(sys.modules, "win32gui", fake_win32gui)
    monkeypatch.setitem(sys.modules, "win32process", fake_win32process)


def test_observe_returns_world_state_with_screenshot_active_window_and_ui_elements(monkeypatch):
    install_fake_win32(monkeypatch, hwnd=123, title="Notepad", pid=456)

    fake_elements = [
        ElementInfo(name="Search", control_type="Button", automation_id="", class_name=""),
        ElementInfo(name="", control_type="Edit", automation_id="addressbar", class_name=""),
    ]
    perception = Perception(ui_automation=FakeUIAutomation(elements=fake_elements))

    fake_raw = MagicMock(size=(1920, 1080), rgb=b"\x00" * (1920 * 1080 * 3), width=1920, height=1080)
    mock_sct = MagicMock()
    mock_sct.__enter__.return_value = mock_sct
    mock_sct.monitors = [{"left": 0, "top": 0, "width": 1920, "height": 1080}]
    mock_sct.grab.return_value = fake_raw

    with patch("reborn.services.perception.mss.mss", return_value=mock_sct), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "notepad.exe"
        result = perception.observe()

    assert isinstance(result, WorldState)
    assert isinstance(result.captured_at, datetime)
    assert result.screenshot.width == 1920
    assert result.active_window.title == "Notepad"
    assert result.active_window.process_name == "notepad.exe"
    assert len(result.ui_elements) == 2
    assert result.ui_elements[0].name == "Search"
    assert result.ui_elements[0].control_type == "Button"
    assert result.ui_elements[1].automation_id == "addressbar"


def test_observe_degrades_to_no_screenshot_on_capture_failure(monkeypatch):
    install_fake_win32(monkeypatch, hwnd=123, title="Notepad", pid=456)
    perception = Perception(ui_automation=FakeUIAutomation(elements=[]))

    with patch("reborn.services.perception.mss.mss", side_effect=Exception("boom")), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "notepad.exe"
        result = perception.observe()

    # Screenshot capture failing must never prevent a valid WorldState —
    # this is the entire reason screenshot became optional.
    assert isinstance(result, WorldState)
    assert result.screenshot is None
    assert result.active_window.title == "Notepad"


def test_observe_degrades_to_empty_ui_elements_on_automation_failure(monkeypatch):
    install_fake_win32(monkeypatch, hwnd=123, title="Notepad", pid=456)
    perception = Perception(ui_automation=FakeUIAutomation(error=UIAutomationError("boom")))

    fake_raw = MagicMock(size=(100, 100), rgb=b"\x00" * (100 * 100 * 3), width=100, height=100)
    mock_sct = MagicMock()
    mock_sct.__enter__.return_value = mock_sct
    mock_sct.monitors = [{"left": 0, "top": 0, "width": 100, "height": 100}]
    mock_sct.grab.return_value = fake_raw

    with patch("reborn.services.perception.mss.mss", return_value=mock_sct), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "notepad.exe"
        result = perception.observe()

    # A UI Automation failure must never be fatal to observe(), and must
    # never fabricate elements — an empty tuple is the honest result.
    assert result.ui_elements == ()
    assert result.active_window.title == "Notepad"


def test_observe_returns_empty_ui_elements_when_no_active_window(monkeypatch):
    install_fake_win32(monkeypatch, hwnd=0)  # 0 => "no foreground window"
    fake_automation = FakeUIAutomation(elements=[ElementInfo("x", "Button", "", "")])
    perception = Perception(ui_automation=fake_automation)

    with patch("reborn.services.perception.mss.mss", side_effect=Exception("boom")):
        result = perception.observe()

    assert result.active_window is None
    assert result.ui_elements == ()
    # Must not even attempt UI Automation without a window title to search for.
    assert fake_automation.find_window_calls == []


def test_capture_screen_raises_runtime_error_on_failure():
    perception = Perception(ui_automation=FakeUIAutomation())
    with patch("reborn.services.perception.mss.mss", side_effect=Exception("boom")):
        with pytest.raises(RuntimeError):
            perception._capture_screen()


def test_get_active_window_returns_none_when_no_foreground_window(monkeypatch):
    install_fake_win32(monkeypatch, hwnd=0)
    perception = Perception(ui_automation=FakeUIAutomation())
    assert perception._get_active_window() is None


def test_get_active_window_returns_none_on_exception(monkeypatch):
    install_fake_win32(monkeypatch, fail=True)
    perception = Perception(ui_automation=FakeUIAutomation())
    assert perception._get_active_window() is None
