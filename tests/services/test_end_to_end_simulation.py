"""
Simulated end-to-end pipeline test.

This wires together the REAL Agent, Perception, GoalEvaluator,
Planner, and Executor — not fakes of those services — and fakes only
the lowest-level boundaries no unit test should reach across: the
reasoning model (ScriptedReasoningClient) and the OS/UI Automation
backend (SimulatedChromeUIAutomation + fake win32gui/win32process).

This is explicitly NOT a substitute for the real Windows end-to-end
test requested (goal: "Open Google in Chrome" against an actual
Chrome window on a real desktop). No Windows desktop is available in
this execution environment, so that test could not be run — see the
final implementation report and JOURNEY.md, which say this plainly
rather than presenting this simulation as if it were that test.

What this test does prove, with real production code on every layer
except the two boundaries named above:
  - Perception can build a WorldState purely from structured UI
    Automation state, with screenshot=None throughout (no VLM, no
    screenshot, on the entire normal path).
  - GoalEvaluator and Planner both function correctly against a
    screenshot-less WorldState.
  - Planner's TYPE_INTO_ELEMENT output correctly round-trips through
    the domain Action union into Executor's semantic-action dispatch.
  - Executor resolves that action against the currently active
    window via UIAutomationService, and the resulting change (a
    simulated Chrome navigation) is visible to the very next
    Perception cycle.
  - GoalEvaluator then correctly recognizes the goal as complete from
    that new observation, and Agent stops.
"""

import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from reborn.domain.goal import Goal
from reborn.services.agent import Agent
from reborn.services.executor import Executor
from reborn.services.goal_evaluator import GoalEvaluator
from reborn.services.perception import Perception
from reborn.services.planner import Planner
from reborn.services.ui_automation import (
    ElementInfo,
    ElementNotFoundError,
    ElementQuery,
    WindowNotFoundError,
)


class ScriptedReasoningClient:
    """
    Returns scripted responses in order, regardless of whether the
    caller is GoalEvaluator or Planner — matching how main.py actually
    wires a single ReasoningClient instance to both.
    """

    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls: list[tuple[str, bytes | None]] = []

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        self.calls.append((prompt, image_bytes))
        return self._responses.pop(0)


class SimulatedChromeUIAutomation:
    """
    Stateful fake standing in for both pywinauto (via
    UIAutomationService's public surface) and the thing being
    controlled (a Chrome window with an address bar). Shared as the
    single `ui_automation` dependency for both Perception and
    Executor, so an action Executor performs is visible to
    Perception's very next observation — exactly as it would be with
    a real shared OS/UI Automation state.
    """

    def __init__(self):
        self.window_title = "New Tab - Google Chrome"
        self._window = object()
        self._address_bar = object()

    # -- surface used by Perception --
    def find_window(self, title_contains: str):
        if title_contains.casefold() not in self.window_title.casefold():
            raise WindowNotFoundError(title_contains)
        return self._window

    def enumerate_elements(self, window):
        return [
            ElementInfo(
                name="Address and search bar",
                control_type="Edit",
                automation_id="addressbar",
                class_name="",
            ),
        ]

    # -- surface used by Executor --
    def find_active_window(self):
        return self._window

    def find_unique_element(self, window, query):
        if query.automation_id == "addressbar" or query.name == "Address and search bar":
            return self._address_bar
        raise ElementNotFoundError(repr(query))

    def type_into(self, element, text, select_existing=True):
        assert element is self._address_bar
        # Simulates a real Chrome navigation completing: the window
        # title updates to reflect the loaded page.
        if "google.com" in text:
            self.window_title = "Google - Google Chrome"


def install_fake_win32(monkeypatch, browser: SimulatedChromeUIAutomation, hwnd=123, pid=456):
    """
    Reads browser.window_title dynamically on every call, so
    Perception observes whatever Executor's last action actually
    changed — not a value frozen at test setup.
    """
    fake_win32gui = SimpleNamespace(
        GetForegroundWindow=lambda: hwnd,
        GetWindowText=lambda h: browser.window_title,
    )
    fake_win32process = SimpleNamespace(GetWindowThreadProcessId=lambda h: (0, pid))
    monkeypatch.setitem(sys.modules, "win32gui", fake_win32gui)
    monkeypatch.setitem(sys.modules, "win32process", fake_win32process)


def test_end_to_end_open_google_in_chrome_via_semantic_actions(monkeypatch):
    browser = SimulatedChromeUIAutomation()
    install_fake_win32(monkeypatch, browser)

    reasoning_client = ScriptedReasoningClient(
        [
            '{"completed": false, "reason": "Chrome shows the new tab page, not Google"}',
            '{"action": "TYPE_INTO_ELEMENT", "element": "Address and search bar", "text": "https://google.com"}',
            '{"completed": true, "reason": "Chrome now shows Google"}',
        ]
    )

    agent = Agent(
        perception=Perception(ui_automation=browser),
        goal_evaluator=GoalEvaluator(reasoning_client=reasoning_client),
        planner=Planner(reasoning_client=reasoning_client),
        executor=Executor(ui_automation=browser),
        max_cycles=5,
    )

    # No display in this environment — screenshot capture fails and
    # degrades to None throughout, proving the normal path needs no
    # screenshot and therefore no VLM at any point in this run.
    with patch("reborn.services.perception.mss.mss", side_effect=Exception("no display")), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "chrome.exe"
        result = agent.run(Goal(objective="Open Google in Chrome"))

    assert result.cycles_run == 2
    assert result.reason == "Chrome now shows Google"
    assert browser.window_title == "Google - Google Chrome"

    # Every reasoning call happened with image_bytes=None — the model
    # was never sent a screenshot or asked to interpret one.
    assert all(image_bytes is None for _, image_bytes in reasoning_client.calls)
    assert len(reasoning_client.calls) == 3  # evaluate, plan, evaluate


# ----------------------------------------------------------------------
# Structured selectors surviving an unstable element name
#
# The problem this phase fixes, made concrete: real Windows testing
# (reported separately, not reproduced here) found that Chrome's
# address bar reports its *current URL* as its accessible name — a
# value that changes on every navigation. A bare
# ElementQuery(name=<url captured at observation time>) is therefore
# already describing stale content by the time an action executes.
#
# RealisticElementUIAutomation below is deliberately more faithful
# than SimulatedChromeUIAutomation above: its find_unique_element
# implements genuine AND-matching over the element's actual current
# properties — the same semantics
# UIAutomationService.find_unique_element implements for real — so
# these tests *prove* the fix via real matching logic, not a
# hand-coded shortcut for this one scenario.
# ----------------------------------------------------------------------


class RealisticAddressBarUIAutomation:
    """
    Simulates exactly one element — an address-bar-like control whose
    `name` mutates to reflect whatever was last typed into it (mirrors
    Chrome's real, empirically observed behavior), while
    control_type/automation_id/class_name stay fixed, since those
    describe the control itself rather than its displayed content.
    """

    def __init__(self, initial_name: str):
        self._name = initial_name
        self.window_title = "Chrome"
        self._window = object()
        self._element = object()

    def _current_info(self) -> ElementInfo:
        return ElementInfo(
            name=self._name, control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"
        )

    def find_window(self, title_contains: str):
        return self._window

    def enumerate_elements(self, window):
        return [self._current_info()]

    def find_active_window(self):
        return self._window

    def find_unique_element(self, window, query):
        # Genuine AND-matching against the element's *current* state —
        # not a shortcut — so a match here means the query would
        # really have resolved correctly at this point in time.
        info = self._current_info()
        matched = (
            (query.name is None or query.name == info.name)
            and (query.control_type is None or query.control_type == info.control_type)
            and (query.automation_id is None or query.automation_id == info.automation_id)
            and (query.class_name is None or query.class_name == info.class_name)
        )
        if not matched:
            raise ElementNotFoundError(repr(query))
        return self._element

    def type_into(self, element, text, select_existing=True):
        assert element is self._element
        self._name = text  # Chrome's real behavior: name becomes the newly-typed URL
        if "google.com" in text:
            self.window_title = "Google - Google Chrome"


def test_structured_selector_resolves_element_despite_unstable_name():
    browser = RealisticAddressBarUIAutomation(initial_name="chatgpt.com/c/old-conversation-id")
    selector_query = ElementQuery(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews")

    # A selector built from stable properties succeeds regardless of
    # the element's current (unstable) name.
    target = browser.find_unique_element(browser.find_active_window(), selector_query)
    browser.type_into(target, "https://www.google.com")

    assert browser._name == "https://www.google.com"
    assert browser.window_title == "Google - Google Chrome"


def test_bare_stale_name_query_fails_after_the_name_changes():
    # The exact failure mode this phase fixes, proven directly: a
    # query built from a name observed before navigation no longer
    # matches the same element after that name has changed — which is
    # exactly what would happen if Planner kept reusing a name it
    # observed in an earlier cycle.
    browser = RealisticAddressBarUIAutomation(initial_name="chatgpt.com/c/old-conversation-id")
    browser.type_into(browser._element, "https://www.google.com")  # name is now the new URL

    stale_name_query = ElementQuery(name="chatgpt.com/c/old-conversation-id")

    with pytest.raises(ElementNotFoundError):
        browser.find_unique_element(browser.find_active_window(), stale_name_query)


def test_end_to_end_navigation_via_structured_selector_survives_unstable_name(monkeypatch):
    """
    Full pipeline (real Agent/Perception/GoalEvaluator/Planner/
    Executor), where the planner is scripted to emit a structured
    selector rather than the element's (unstable) visible name —
    proving the complete path works end-to-end, not just the
    UIAutomationService matching logic in isolation above.
    """
    browser = RealisticAddressBarUIAutomation(initial_name="chatgpt.com/c/old-conversation-id")
    install_fake_win32(monkeypatch, browser)

    reasoning_client = ScriptedReasoningClient(
        [
            '{"completed": false, "reason": "not yet on google"}',
            '{"action": "TYPE_INTO_ELEMENT", "element": "Address bar", '
            '"selector": {"control_type": "Edit", "automation_id": "view_1012", '
            '"class_name": "OmniboxViewViews"}, "text": "https://www.google.com"}',
            '{"completed": true, "reason": "Chrome now shows Google"}',
        ]
    )

    agent = Agent(
        perception=Perception(ui_automation=browser),
        goal_evaluator=GoalEvaluator(reasoning_client=reasoning_client),
        planner=Planner(reasoning_client=reasoning_client),
        executor=Executor(ui_automation=browser),
        max_cycles=5,
    )

    with patch("reborn.services.perception.mss.mss", side_effect=Exception("no display")), \
         patch("reborn.services.perception.psutil.Process") as mock_process:
        mock_process.return_value.name.return_value = "chrome.exe"
        result = agent.run(Goal(objective="Open Google in Chrome"))

    assert result.cycles_run == 2
    assert browser.window_title == "Google - Google Chrome"
    assert browser._name == "https://www.google.com"
