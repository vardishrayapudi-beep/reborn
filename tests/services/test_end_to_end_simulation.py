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

from reborn.domain.goal import Goal
from reborn.services.agent import Agent
from reborn.services.executor import Executor
from reborn.services.goal_evaluator import GoalEvaluator
from reborn.services.perception import Perception
from reborn.services.planner import Planner
from reborn.services.ui_automation import ElementInfo, ElementNotFoundError, WindowNotFoundError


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
