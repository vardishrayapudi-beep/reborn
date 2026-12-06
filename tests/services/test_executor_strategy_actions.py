import subprocess
import sys
import types
import webbrowser

import pytest

try:  # pyautogui needs a display; stub it only where the real one cannot be imported
    import pyautogui  # noqa: F401
except Exception:
    sys.modules["pyautogui"] = types.ModuleType("pyautogui")

from reborn.domain.action import (  # noqa: E402
    FocusWindowAction,
    InstallAppAction,
    OpenAppAction,
    OpenUrlAction,
)
from reborn.services.executor import ExecutionError, Executor  # noqa: E402


@pytest.fixture
def executor():
    return Executor(app_launch_settle_seconds=0, install_timeout_seconds=5)


# --- OpenUrlAction ---------------------------------------------------------


def test_open_url_uses_the_default_browser(executor, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    executor.execute(OpenUrlAction("https://demo.example/app"))
    assert opened == ["https://demo.example/app"]


def test_open_url_reports_when_no_browser_starts(executor, monkeypatch):
    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    with pytest.raises(ExecutionError, match="No browser"):
        executor.execute(OpenUrlAction("https://demo.example/app"))


# --- InstallAppAction ------------------------------------------------------


def test_install_runs_winget_with_an_argument_list_and_no_shell(executor, monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"], captured["kwargs"] = command, kwargs
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    executor.execute(InstallAppAction("Publisher.Package"))

    assert captured["command"][:4] == ["winget", "install", "--id", "Publisher.Package"]
    assert "--exact" in captured["command"] and "--silent" in captured["command"]
    assert isinstance(captured["command"], list)
    assert not captured["kwargs"].get("shell")
    assert captured["kwargs"]["timeout"] == 5


def test_install_failure_surfaces_as_execution_error_with_context(executor, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda c, **k: subprocess.CompletedProcess(
        c, 1, stdout="No package found", stderr=""))
    with pytest.raises(ExecutionError, match=r"Publisher\.Package.*exit 1.*No package found"):
        executor.execute(InstallAppAction("Publisher.Package"))


def test_install_without_winget_and_on_timeout_are_execution_errors(executor, monkeypatch):
    def no_winget(*a, **k):
        raise FileNotFoundError("winget")

    monkeypatch.setattr(subprocess, "run", no_winget)
    with pytest.raises(ExecutionError, match="winget is not available"):
        executor.execute(InstallAppAction("Publisher.Package"))

    def too_slow(*a, **k):
        raise subprocess.TimeoutExpired("winget", 5)

    monkeypatch.setattr(subprocess, "run", too_slow)
    with pytest.raises(ExecutionError, match="timed out"):
        executor.execute(InstallAppAction("Publisher.Package"))


# --- FocusWindowAction -----------------------------------------------------


class FakeWin32:
    """Stands in for win32gui + win32con; windows: {hwnd: (title, visible, iconic)}."""

    SW_RESTORE = 9

    def __init__(self, windows):
        self.windows, self.foreground, self.restored = windows, None, []

    def EnumWindows(self, callback, extra):
        for hwnd in self.windows:
            callback(hwnd, extra)

    def IsWindowVisible(self, hwnd):
        return self.windows[hwnd][1]

    def GetWindowText(self, hwnd):
        return self.windows[hwnd][0]

    def IsIconic(self, hwnd):
        return self.windows[hwnd][2]

    def ShowWindow(self, hwnd, cmd):
        self.restored.append((hwnd, cmd))

    def SetForegroundWindow(self, hwnd):
        self.foreground = hwnd


@pytest.fixture
def win32(monkeypatch):
    def install(windows):
        fake = FakeWin32(windows)
        monkeypatch.setitem(sys.modules, "win32gui", fake)
        monkeypatch.setitem(sys.modules, "win32con", fake)
        return fake

    return install


def test_focus_picks_the_visible_window_whose_title_matches(executor, win32):
    fake = win32({1: ("Calculator", True, False), 2: ("Untitled - Notepad", False, False),
                  3: ("Draft - NOTEPAD", True, False)})
    executor.execute(FocusWindowAction("notepad"))
    assert fake.foreground == 3  # 2 matches by title but is not visible


def test_focus_restores_a_minimised_window_first(executor, win32):
    fake = win32({7: ("Demo App", True, True)})
    executor.execute(FocusWindowAction("demo"))
    assert fake.restored == [(7, 9)] and fake.foreground == 7


def test_focus_with_no_matching_window_is_an_execution_error(executor, win32):
    win32({1: ("Calculator", True, False)})
    with pytest.raises(ExecutionError, match="No visible window"):
        executor.execute(FocusWindowAction("demo"))


# --- existing behaviour is untouched --------------------------------------


def test_open_app_launches_allowlisted_app_without_a_shell_and_settles(monkeypatch):
    launched, slept = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: launched.append((cmd, kw)))
    monkeypatch.setattr("reborn.services.executor.time.sleep", slept.append)
    Executor(app_launch_settle_seconds=1.5).execute(OpenAppAction("notepad"))
    assert launched == [(["notepad.exe"], {})]  # argument list, no shell kwarg
    assert slept == [1.5]


def test_open_app_for_an_unlisted_app_is_an_execution_error_so_the_engine_can_fall_through(monkeypatch):
    launched = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    with pytest.raises(ExecutionError, match="allowlist"):
        Executor(app_launch_settle_seconds=0).execute(OpenAppAction("Demo App"))
    assert launched == []


def test_can_launch_reflects_the_allowlist():
    executor = Executor(allowed_apps={"Spotify": "C:\\Apps\\spotify.exe"})
    assert executor.can_launch("spotify") and executor.can_launch("  SPOTIFY.exe ")
    assert not executor.can_launch("notepad")  # a custom list replaces the defaults


def test_a_registry_app_launches_through_its_executable_path_without_a_shell(monkeypatch):
    launched = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: launched.append((cmd, kw)))
    monkeypatch.setattr("reborn.services.executor.time.sleep", lambda s: None)
    executor = Executor(allowed_apps={"Spotify": "C:\\Program Files\\Spotify\\spotify.exe"})
    executor.execute(OpenAppAction("Spotify"))
    assert launched == [(["C:\\Program Files\\Spotify\\spotify.exe"], {})]
