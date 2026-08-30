from unittest.mock import patch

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
from reborn.services.execution_error import ExecutionError
from reborn.services.executor import Executor
from reborn.services.ui_automation import (
    AmbiguousElementError,
    ElementNotFoundError,
    ElementQuery,
    WindowNotFoundError,
)


class FakePyAutoGUI:
    """
    Test double for the pyautogui module surface Executor uses.
    Injected via `pyautogui_factory` rather than patching the real
    module — pyautogui can't even be imported on this platform (see
    executor.py's class docstring), so there is no real module
    attribute to patch.
    """

    def __init__(self, fail: bool = False):
        self._fail = fail
        self.click_calls: list[tuple[int, int]] = []
        self.write_calls: list[str] = []
        self.press_calls: list[str] = []
        self.hotkey_calls: list[tuple[str, ...]] = []

    def _maybe_fail(self):
        if self._fail:
            raise RuntimeError("boom")

    def click(self, x, y):
        self._maybe_fail()
        self.click_calls.append((x, y))

    def write(self, text):
        self._maybe_fail()
        self.write_calls.append(text)

    def press(self, key):
        self._maybe_fail()
        self.press_calls.append(key)

    def hotkey(self, *keys):
        self._maybe_fail()
        self.hotkey_calls.append(keys)


class FakeUIAutomation:
    """
    Test double for the UIAutomationService surface Executor uses for
    semantic actions. Avoids coupling these tests to
    UIAutomationService's own pywinauto/fake-desktop machinery, which
    is already covered by test_ui_automation.py.
    """

    def __init__(self, window=object(), element=object(), find_active_window_error=None, find_unique_element_error=None):
        self._window = window
        self._element = element
        self._find_active_window_error = find_active_window_error
        self._find_unique_element_error = find_unique_element_error
        self.find_unique_element_calls: list[tuple[object, ElementQuery]] = []
        self.invoke_calls: list[object] = []
        self.type_into_calls: list[tuple[object, str]] = []

    def find_active_window(self):
        if self._find_active_window_error is not None:
            raise self._find_active_window_error
        return self._window

    def find_unique_element(self, window, query):
        self.find_unique_element_calls.append((window, query))
        if self._find_unique_element_error is not None:
            raise self._find_unique_element_error
        return self._element

    def invoke(self, element):
        self.invoke_calls.append(element)

    def type_into(self, element, text, select_existing=True):
        self.type_into_calls.append((element, text))


def make_executor(*, pyautogui=None, ui_automation=None, **kwargs) -> Executor:
    return Executor(
        pyautogui_factory=lambda: pyautogui or FakePyAutoGUI(),
        ui_automation=ui_automation or FakeUIAutomation(),
        **kwargs,
    )


# ----------------------------------------------------------------------
# Existing coordinate/keyboard actions — unchanged behavior, now via a
# fake pyautogui rather than patching the (unimportable here) real one.
# ----------------------------------------------------------------------


def test_execute_click_action_calls_pyautogui_click():
    fake = FakePyAutoGUI()
    executor = make_executor(pyautogui=fake)
    executor.execute(ClickAction(x=100, y=200))
    assert fake.click_calls == [(100, 200)]


def test_execute_type_action_calls_pyautogui_write():
    fake = FakePyAutoGUI()
    executor = make_executor(pyautogui=fake)
    executor.execute(TypeAction(text="hello"))
    assert fake.write_calls == ["hello"]


def test_execute_press_key_action_single_key():
    fake = FakePyAutoGUI()
    executor = make_executor(pyautogui=fake)
    executor.execute(PressKeyAction(key="enter"))
    assert fake.press_calls == ["enter"]


def test_execute_press_key_action_combo():
    fake = FakePyAutoGUI()
    executor = make_executor(pyautogui=fake)
    executor.execute(PressKeyAction(key="ctrl+c"))
    assert fake.hotkey_calls == [("ctrl", "c")]


def test_execute_open_app_action_launches_subprocess_and_waits_to_settle():
    executor = make_executor(app_launch_settle_seconds=1.5)
    with patch("reborn.services.executor.subprocess.Popen") as mock_popen, \
         patch("reborn.services.executor.time.sleep") as mock_sleep:
        executor.execute(OpenAppAction(app_name="notepad.exe"))
    mock_popen.assert_called_once_with("notepad.exe", shell=True)
    mock_sleep.assert_called_once_with(1.5)


def test_execute_wait_action_sleeps_for_duration():
    executor = make_executor()
    with patch("reborn.services.executor.time.sleep") as mock_sleep:
        executor.execute(WaitAction(seconds=1.5))
    mock_sleep.assert_called_once_with(1.5)


def test_execute_raises_execution_error_on_underlying_failure():
    executor = make_executor(pyautogui=FakePyAutoGUI(fail=True))
    with pytest.raises(ExecutionError):
        executor.execute(ClickAction(x=1, y=1))


def test_execute_raises_execution_error_when_app_launch_fails():
    executor = make_executor()
    with patch(
        "reborn.services.executor.subprocess.Popen",
        side_effect=FileNotFoundError("not found"),
    ):
        with pytest.raises(ExecutionError):
            executor.execute(OpenAppAction(app_name="doesnotexist.exe"))


# ----------------------------------------------------------------------
# Semantic UI actions
# ----------------------------------------------------------------------


def test_execute_click_element_action_resolves_active_window_and_invokes():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)

    executor.execute(ClickElementAction(element="Search"))

    assert automation.find_unique_element_calls == [(window, ElementQuery(name="Search"))]
    assert automation.invoke_calls == [element]


def test_execute_type_into_element_action_resolves_focuses_and_types():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)

    executor.execute(TypeIntoElementAction(element="Address bar", text="https://google.com"))

    assert automation.find_unique_element_calls == [(window, ElementQuery(name="Address bar"))]
    assert automation.type_into_calls == [(element, "https://google.com")]


def test_execute_click_element_action_wraps_window_not_found_error():
    automation = FakeUIAutomation(find_active_window_error=WindowNotFoundError("no window"))
    executor = make_executor(ui_automation=automation)

    with pytest.raises(ExecutionError):
        executor.execute(ClickElementAction(element="Search"))


def test_execute_click_element_action_wraps_ambiguous_element_error():
    # Two same-named controls: Executor must fail loudly through
    # ExecutionError, never silently pick one.
    automation = FakeUIAutomation(find_unique_element_error=AmbiguousElementError("ambiguous"))
    executor = make_executor(ui_automation=automation)

    with pytest.raises(ExecutionError):
        executor.execute(ClickElementAction(element="OK"))


def test_execute_type_into_element_action_wraps_element_not_found():
    from reborn.services.ui_automation import ElementNotFoundError

    automation = FakeUIAutomation(find_unique_element_error=ElementNotFoundError("not found"))
    executor = make_executor(ui_automation=automation)

    with pytest.raises(ExecutionError):
        executor.execute(TypeIntoElementAction(element="Address bar", text="hello"))


def test_click_element_does_not_press_enter_or_any_other_key():
    # TypeIntoElementAction must not implicitly submit — Enter is a
    # separate, planner-decided PressKeyAction.
    fake_pyautogui = FakePyAutoGUI()
    automation = FakeUIAutomation()
    executor = make_executor(pyautogui=fake_pyautogui, ui_automation=automation)

    executor.execute(TypeIntoElementAction(element="Address bar", text="https://google.com"))

    assert fake_pyautogui.press_calls == []
    assert fake_pyautogui.hotkey_calls == []


# ----------------------------------------------------------------------
# PyAutoGUI factory laziness/caching and unavailability
# ----------------------------------------------------------------------


def test_pyautogui_factory_is_called_lazily_and_cached():
    calls = []

    def factory():
        calls.append(1)
        return FakePyAutoGUI()

    executor = Executor(pyautogui_factory=factory, ui_automation=FakeUIAutomation())
    assert calls == []  # not called at construction time

    executor.execute(ClickAction(x=1, y=1))
    executor.execute(ClickAction(x=2, y=2))

    assert len(calls) == 1  # cached after first real use


def test_pyautogui_unavailable_wraps_into_execution_error():
    def failing_factory():
        raise RuntimeError("no display")

    executor = Executor(pyautogui_factory=failing_factory, ui_automation=FakeUIAutomation())

    with pytest.raises(ExecutionError):
        executor.execute(ClickAction(x=1, y=1))


def test_unsupported_action_type_raises_execution_error():
    executor = make_executor()

    class NotAnAction:
        pass

    with pytest.raises(ExecutionError):
        executor._dispatch(NotAnAction())


# ----------------------------------------------------------------------
# Structured selector resolution
# ----------------------------------------------------------------------


def test_execute_click_element_action_uses_selector_when_present():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)
    selector = ElementSelector(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews")

    # element is deliberately an unstable/stale value (e.g. what a
    # Chrome address bar's name looked like before this navigation) -
    # the selector, not this name, must be what actually gets used.
    executor.execute(ClickElementAction(element="chatgpt.com/c/old-stale-url", selector=selector))

    assert automation.find_unique_element_calls == [
        (window, ElementQuery(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"))
    ]
    assert automation.invoke_calls == [element]


def test_execute_type_into_element_action_uses_selector_when_present():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)
    selector = ElementSelector(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews")

    executor.execute(TypeIntoElementAction(selector=selector, text="https://www.google.com"))

    assert automation.find_unique_element_calls == [
        (window, ElementQuery(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"))
    ]
    assert automation.type_into_calls == [(element, "https://www.google.com")]


def test_execute_click_element_action_falls_back_to_name_when_no_selector():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)

    executor.execute(ClickElementAction(element="Search"))

    assert automation.find_unique_element_calls == [(window, ElementQuery(name="Search"))]


def test_execute_click_element_action_with_selector_and_no_element_name():
    window = object()
    element = object()
    automation = FakeUIAutomation(window=window, element=element)
    executor = make_executor(ui_automation=automation)
    selector = ElementSelector(automation_id="view_1012")

    executor.execute(ClickElementAction(selector=selector))

    assert automation.find_unique_element_calls == [(window, ElementQuery(automation_id="view_1012"))]


def test_execute_click_element_action_wraps_ambiguous_selector_match():
    # Two elements both matching a structured selector must fail
    # loudly through ExecutionError, exactly like the bare-name case -
    # a selector is not exempt from the "never guess" rule.
    automation = FakeUIAutomation(find_unique_element_error=AmbiguousElementError("ambiguous"))
    executor = make_executor(ui_automation=automation)
    selector = ElementSelector(control_type="Edit")

    with pytest.raises(ExecutionError):
        executor.execute(ClickElementAction(selector=selector))


def test_execute_type_into_element_action_wraps_selector_not_found():
    automation = FakeUIAutomation(find_unique_element_error=ElementNotFoundError("not found"))
    executor = make_executor(ui_automation=automation)
    selector = ElementSelector(automation_id="does-not-exist")

    with pytest.raises(ExecutionError):
        executor.execute(TypeIntoElementAction(selector=selector, text="hello"))
