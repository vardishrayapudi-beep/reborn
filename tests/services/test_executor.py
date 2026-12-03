from unittest.mock import patch

import pytest

from reborn.domain.action import (
    ClickAction,
    OpenAppAction,
    PressKeyAction,
    TypeAction,
    WaitAction,
)
from reborn.services.execution_error import ExecutionError
from reborn.services.executor import Executor


def test_execute_click_action_calls_pyautogui_click():
    executor = Executor()
    with patch("reborn.services.executor.pyautogui.click") as mock_click:
        executor.execute(ClickAction(x=100, y=200))
    mock_click.assert_called_once_with(100, 200)


def test_execute_type_action_calls_pyautogui_write():
    executor = Executor()
    with patch("reborn.services.executor.pyautogui.write") as mock_write:
        executor.execute(TypeAction(text="hello"))
    mock_write.assert_called_once_with("hello")


def test_execute_press_key_action_single_key():
    executor = Executor()
    with patch("reborn.services.executor.pyautogui.press") as mock_press:
        executor.execute(PressKeyAction(key="enter"))
    mock_press.assert_called_once_with("enter")


def test_execute_press_key_action_combo():
    executor = Executor()
    with patch("reborn.services.executor.pyautogui.hotkey") as mock_hotkey:
        executor.execute(PressKeyAction(key="ctrl+c"))
    mock_hotkey.assert_called_once_with("ctrl", "c")


def test_execute_open_app_action_launches_subprocess_and_waits_to_settle():
    executor = Executor(app_launch_settle_seconds=1.5)
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep") as mock_sleep:
        executor.execute(OpenAppAction(app_name="notepad.exe"))
    mock_popen.assert_called_once_with(["notepad.exe"])
    mock_sleep.assert_called_once_with(1.5)


def test_execute_wait_action_sleeps_for_duration():
    executor = Executor()
    with patch("reborn.services.executor.time.sleep") as mock_sleep:
        executor.execute(WaitAction(seconds=1.5))
    mock_sleep.assert_called_once_with(1.5)


def test_execute_raises_execution_error_on_underlying_failure():
    executor = Executor()
    with patch("reborn.services.executor.pyautogui.click", side_effect=Exception("boom")):
        with pytest.raises(ExecutionError):
            executor.execute(ClickAction(x=1, y=1))


def test_execute_raises_execution_error_when_app_launch_fails():
    executor = Executor()
    with patch(
        "reborn.services.executor.subprocess.Popen",
        side_effect=FileNotFoundError("not found"),
    ):
        with pytest.raises(ExecutionError):
            executor.execute(OpenAppAction(app_name="notepad"))


def test_open_app_never_uses_a_shell():
    executor = Executor()
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep"):
        executor.execute(OpenAppAction(app_name="notepad"))
    assert "shell" not in mock_popen.call_args.kwargs


@pytest.mark.parametrize("name", ["Notepad", "NOTEPAD.EXE", "  notepad  "])
def test_open_app_name_matching_is_case_and_suffix_insensitive(name):
    executor = Executor()
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep"):
        executor.execute(OpenAppAction(app_name=name))
    mock_popen.assert_called_once_with(["notepad.exe"])


@pytest.mark.parametrize(
    "name",
    ["notepad & del important.txt", "cmd.exe", "powershell", "calc | whoami", "../../evil"],
)
def test_open_app_rejects_anything_not_on_allowlist(name):
    executor = Executor()
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep") as mock_sleep:
        with pytest.raises(ExecutionError):
            executor.execute(OpenAppAction(app_name=name))
    mock_popen.assert_not_called()
    mock_sleep.assert_not_called()


def test_open_app_supports_custom_allowlist():
    executor = Executor(allowed_apps={"Chrome": "chrome.exe"})
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep"):
        executor.execute(OpenAppAction(app_name="chrome"))
        mock_popen.assert_called_once_with(["chrome.exe"])
        with pytest.raises(ExecutionError):
            executor.execute(OpenAppAction(app_name="notepad"))
