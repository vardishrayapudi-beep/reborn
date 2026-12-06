import subprocess
import time
import webbrowser
from collections.abc import Mapping

import pyautogui

from reborn.domain.action import (
    Action,
    ClickAction,
    FocusWindowAction,
    InstallAppAction,
    OpenAppAction,
    OpenUrlAction,
    PressKeyAction,
    TypeAction,
    WaitAction,
)
from reborn.services.app_allowlist import (
    DEFAULT_ALLOWED_APPS,
    normalize_allowlist,
    normalize_app_name,
    resolve_app,
)
from reborn.services.execution_error import ExecutionError

__all__ = ["Executor", "ExecutionError"]


class Executor:
    """
    Executes exactly one Action.

    Owns execution exclusively. Never plans, never reasons about
    goals, never judges outcomes — it performs the given Action and
    returns. "Success" here means only "the action was mechanically
    carried out," not "the goal moved closer to completion."
    """

    def __init__(
        self,
        app_launch_settle_seconds: float = 1.5,
        install_timeout_seconds: float = 900.0,
        allowed_apps: Mapping[str, str] | None = None,
    ) -> None:
        self._app_launch_settle_seconds = app_launch_settle_seconds
        self._install_timeout_seconds = install_timeout_seconds
        self._allowed_apps = normalize_allowlist(
            DEFAULT_ALLOWED_APPS if allowed_apps is None else allowed_apps
        )

    def can_launch(self, app_name: str) -> bool:
        """True if OpenAppAction(app_name) is allowed to run. StrategyCatalog uses
        this so it never offers a route (least of all an irreversible install)
        whose launch step the allowlist would then refuse."""
        return normalize_app_name(app_name) in self._allowed_apps

    def execute(self, action: Action) -> None:
        try:
            self._dispatch(action)
        except ExecutionError:
            raise
        except Exception as exc:
            raise ExecutionError(f"Failed to execute {action!r}") from exc

    def _dispatch(self, action: Action) -> None:
        match action:
            case ClickAction(x=x, y=y):
                pyautogui.click(x, y)
            case TypeAction(text=text):
                pyautogui.write(text)
            case PressKeyAction(key=key):
                self._press_key(key)
            case OpenAppAction(app_name=app_name):
                self._open_app(app_name)
            case WaitAction(seconds=seconds):
                time.sleep(seconds)
            case OpenUrlAction(url=url):
                self._open_url(url)
            case FocusWindowAction(title_contains=title_contains):
                self._focus_window(title_contains)
            case InstallAppAction(winget_id=winget_id):
                self._install_app(winget_id)
            case _:
                raise ExecutionError(f"Unsupported action type: {type(action).__name__}")

    def _press_key(self, key: str) -> None:
        keys = [k.strip() for k in key.split("+")]
        if len(keys) > 1:
            pyautogui.hotkey(*keys)
        else:
            pyautogui.press(keys[0])

    def _open_app(self, app_name: str) -> None:
        # Security: app_name comes from an LLM reading an untrusted screen.
        # It is resolved against an allowlist and launched as an argument
        # list with no shell, so it can never be interpreted as a command
        # line (no '&', '|', or '>' tricks). Unknown apps raise
        # ExecutionError before anything is launched.
        executable = resolve_app(app_name, self._allowed_apps)
        subprocess.Popen([executable])
        # Popen returns as soon as the OS accepts the launch request,
        # not once the application has actually started and its window
        # exists. Without this, the very next Perception cycle can
        # observe the desktop before the new window is visible, causing
        # GoalEvaluator to (correctly, given what it can see) report the
        # goal as not yet complete — which leads Planner to issue a
        # second OPEN_APP and launch a duplicate instance.
        #
        # This is a mechanical property of *how a process launch
        # completes*, not a judgment about goal completion, so it
        # belongs here rather than in GoalEvaluator/Planner. It reduces
        # the race window for typical lightweight apps; it does not
        # guarantee the window exists for arbitrarily slow-loading
        # applications — a future, more robust version could poll for
        # the window instead of a fixed sleep, but that's out of scope
        # for this fix.
        time.sleep(self._app_launch_settle_seconds)

    def _open_url(self, url: str) -> None:
        # webbrowser.open returns False when no browser could be started.
        if not webbrowser.open(url):
            raise ExecutionError(f"No browser could be opened for {url!r}")

    def _focus_window(self, title_contains: str) -> None:
        # Imported here, not at module top, so adding this action does not
        # make pywin32 a new import-time requirement for the whole Executor.
        import win32con
        import win32gui

        needle = title_contains.lower()
        matches: list[int] = []

        def collect(hwnd: int, _extra: object) -> None:
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if title and needle in title.lower():
                    matches.append(hwnd)

        win32gui.EnumWindows(collect, None)
        if not matches:
            raise ExecutionError(f"No visible window title contains {title_contains!r}")

        hwnd = matches[0]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        # Windows may refuse to move a window to the foreground (foreground-lock
        # rules). That raises here and surfaces as ExecutionError via execute().
        win32gui.SetForegroundWindow(hwnd)

    def _install_app(self, winget_id: str) -> None:
        # List form, no shell: winget_id is validated by InstallAppAction, and
        # even so nothing here is ever interpreted by a shell.
        command = [
            "winget", "install",
            "--id", winget_id,
            "--exact",
            "--silent",
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=self._install_timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise ExecutionError("winget is not available on this system") from exc
        except subprocess.TimeoutExpired as exc:
            raise ExecutionError(
                f"winget install {winget_id} timed out after {self._install_timeout_seconds:.0f}s"
            ) from exc

        if result.returncode != 0:
            tail = (result.stdout or result.stderr or "").strip()[-300:]
            raise ExecutionError(
                f"winget install {winget_id} failed (exit {result.returncode}): {tail}"
            )
