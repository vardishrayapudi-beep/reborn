import subprocess
import time
from typing import Any, Callable

from reborn.domain.action import (
    Action,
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
from reborn.services.ui_automation import ElementQuery, UIAutomationService

__all__ = ["Executor", "ExecutionError"]


class Executor:
    """
    Executes exactly one Action.

    Owns execution exclusively. Never plans, never reasons about
    goals, never judges outcomes — it performs the given Action and
    returns. "Success" here means only "the action was mechanically
    carried out," not "the goal moved closer to completion."

    Coordinate/keyboard-level actions (ClickAction, TypeAction,
    PressKeyAction) still go through PyAutoGUI, unchanged. Semantic UI
    actions (ClickElementAction, TypeIntoElementAction) are delegated
    to an injected UIAutomationService, resolved against whichever
    window currently has OS focus — Executor asks for that window
    fresh on every call via find_active_window() rather than caching
    one, the same "always current, never stale" principle WorldState
    already follows. When a semantic action carries a structured
    ElementSelector, Executor prefers it over the action's bare
    element name — see _resolve_element_query for why. PyAutoGUI
    remains the fallback Executor turns to whenever an action doesn't
    express itself in UI-Automation terms; nothing here removes it.

    PyAutoGUI is obtained through an injectable factory rather than a
    module-level import, mirroring UIAutomationService's own
    pywinauto factory and for the identical reasons (see that class's
    docstring): pyautogui fails even to *import* without a working
    display, so a module-level `import pyautogui` would make this
    entire file — and every ordinary unit test that merely imports it
    — fail in exactly that environment. The factory pattern keeps the
    module importable everywhere and keeps tests running against
    plain fakes rather than a real, display-dependent library.
    """

    def __init__(
        self,
        app_launch_settle_seconds: float = 1.5,
        ui_automation: UIAutomationService | None = None,
        pyautogui_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._app_launch_settle_seconds = app_launch_settle_seconds
        self._ui_automation = ui_automation or UIAutomationService()
        self._pyautogui_factory = pyautogui_factory or self._default_pyautogui_factory
        self._pyautogui: Any | None = None

    @staticmethod
    def _default_pyautogui_factory() -> Any:
        import pyautogui  # noqa: PLC0415 — see class docstring

        return pyautogui

    def _pyautogui_instance(self) -> Any:
        if self._pyautogui is None:
            try:
                self._pyautogui = self._pyautogui_factory()
            except Exception as exc:
                raise ExecutionError("PyAutoGUI is unavailable on this platform/session") from exc
        return self._pyautogui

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
                self._pyautogui_instance().click(x, y)
            case TypeAction(text=text):
                self._pyautogui_instance().write(text)
            case PressKeyAction(key=key):
                self._press_key(key)
            case OpenAppAction(app_name=app_name):
                self._open_app(app_name)
            case WaitAction(seconds=seconds):
                time.sleep(seconds)
            case ClickElementAction(element=element, selector=selector):
                self._click_element(element, selector)
            case TypeIntoElementAction(element=element, text=text, selector=selector):
                self._type_into_element(element, text, selector)
            case _:
                raise ExecutionError(f"Unsupported action type: {type(action).__name__}")

    def _press_key(self, key: str) -> None:
        keys = [k.strip() for k in key.split("+")]
        if len(keys) > 1:
            self._pyautogui_instance().hotkey(*keys)
        else:
            self._pyautogui_instance().press(keys[0])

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

    def _resolve_element_query(
        self, element_name: str, selector: ElementSelector | None
    ) -> ElementQuery:
        """
        Converts a semantic action's targeting information into a
        service-layer ElementQuery.

        This is the one place a domain-level ElementSelector is
        allowed to cross into services.ui_automation.ElementQuery —
        Executor is that boundary, playing the same role in this
        direction that Perception already plays converting
        ElementInfo into UIElementState in the other direction.

        Prefers the structured selector when present:
        automation_id/control_type/class_name are properties of the
        control itself, whereas a bare visible name can be unstable
        (e.g. Chrome's address bar reports the current URL as its
        name — an ElementQuery(name=<url>) built from that name is
        already describing content that may no longer be there by
        the time this action executes). Falls back to the
        visible-name query only when no selector was supplied,
        preserving the original ClickElementAction("Search") /
        TypeIntoElementAction("Search", text) behavior unchanged.
        """
        if selector is not None:
            return ElementQuery(
                name=selector.name,
                control_type=selector.control_type,
                automation_id=selector.automation_id,
                class_name=selector.class_name,
            )
        return ElementQuery(name=element_name)

    def _click_element(self, element_name: str, selector: ElementSelector | None) -> None:
        """
        Resolves the target (structured selector if given, otherwise
        the bare element name) to a control within the currently
        active window and invokes it.

        Uses find_unique_element rather than find_element: an
        ambiguous target — whether a repeated bare name or a selector
        matching more than one control — must fail loudly
        (AmbiguousElementError, wrapped into ExecutionError below)
        rather than have Executor silently guess which one was meant.
        """
        window = self._ui_automation.find_active_window()
        query = self._resolve_element_query(element_name, selector)
        target = self._ui_automation.find_unique_element(window, query)
        self._ui_automation.invoke(target)

    def _type_into_element(
        self, element_name: str, text: str, selector: ElementSelector | None
    ) -> None:
        """
        Resolves the target (structured selector if given, otherwise
        the bare element name) to a control within the currently
        active window, then focuses it, selects its existing content,
        and types `text` into it — via UIAutomationService.type_into.

        Deliberately does not press Enter or any other key afterward:
        that is a separate PressKeyAction, decided by the planner and
        dispatched through the case above, not implied by typing into
        a field.
        """
        window = self._ui_automation.find_active_window()
        query = self._resolve_element_query(element_name, selector)
        target = self._ui_automation.find_unique_element(window, query)
        self._ui_automation.type_into(target, text)
