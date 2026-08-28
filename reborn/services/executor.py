import subprocess
import time

import pyautogui

from reborn.domain.action import (
    Action,
    ClickAction,
    OpenAppAction,
    PressKeyAction,
    TypeAction,
    WaitAction,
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

    def __init__(self, app_launch_settle_seconds: float = 1.5) -> None:
        self._app_launch_settle_seconds = app_launch_settle_seconds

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
            case _:
                raise ExecutionError(f"Unsupported action type: {type(action).__name__}")

    def _press_key(self, key: str) -> None:
        keys = [k.strip() for k in key.split("+")]
        if len(keys) > 1:
            pyautogui.hotkey(*keys)
        else:
            pyautogui.press(keys[0])

    def _open_app(self, app_name: str) -> None:
        subprocess.Popen(app_name, shell=True)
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
