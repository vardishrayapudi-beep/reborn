import json
from datetime import datetime, timezone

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
from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.domain.world_state import UIElementState, WorldState
from reborn.services.planner import Planner, PlanningError
from tests.services.conftest import FakeReasoningClient, make_world_state


def test_plan_returns_click_action():
    client = FakeReasoningClient(json.dumps({"action": "CLICK", "x": 10, "y": 20}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click the Save button"), make_world_state())

    assert action == ClickAction(x=10, y=20)


def test_plan_returns_type_action():
    client = FakeReasoningClient(json.dumps({"action": "TYPE", "text": "hello"}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Type hello"), make_world_state())

    assert action == TypeAction(text="hello")


def test_plan_returns_press_key_action():
    client = FakeReasoningClient(json.dumps({"action": "PRESS_KEY", "key": "enter"}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Press enter"), make_world_state())

    assert action == PressKeyAction(key="enter")


def test_plan_returns_open_app_action():
    client = FakeReasoningClient(json.dumps({"action": "OPEN_APP", "app_name": "notepad.exe"}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Open Notepad"), make_world_state())

    assert action == OpenAppAction(app_name="notepad.exe")


def test_plan_returns_wait_action():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 2.5}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Wait for the page to load"), make_world_state())

    assert action == WaitAction(seconds=2.5)


def test_plan_raises_on_malformed_json():
    planner = Planner(reasoning_client=FakeReasoningClient("not valid json"))

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Do something"), make_world_state())


def test_plan_raises_on_unknown_action_name():
    client = FakeReasoningClient(json.dumps({"action": "SCROLL", "amount": 3}))
    planner = Planner(reasoning_client=client)

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Scroll down"), make_world_state())


def test_plan_raises_on_missing_required_field():
    client = FakeReasoningClient(json.dumps({"action": "CLICK", "x": 10}))  # missing y
    planner = Planner(reasoning_client=client)

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Click something"), make_world_state())


def test_plan_raises_when_reasoning_client_call_itself_fails():
    class BrokenReasoningClient:
        def complete(self, prompt, image_bytes=None):
            raise ConnectionError("network unreachable")

    planner = Planner(reasoning_client=BrokenReasoningClient())

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Open Notepad"), make_world_state())


def test_plan_includes_memory_context_in_prompt_when_provided():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)
    past_record = MemoryRecord(
        goal_objective="Open Notepad",
        completed=False,
        reason="OPEN_APP alone was not enough last time",
        cycles_run=2,
        actions_taken=(),
        created_at=datetime.now(timezone.utc),
    )

    planner.plan(Goal(objective="Open Notepad"), make_world_state(), [past_record])

    prompt, _ = client.calls[0]
    assert "OPEN_APP alone was not enough last time" in prompt


def test_plan_works_without_memory_argument():
    """relevant_memories is optional — existing callers that omit it still work."""
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Open Notepad"), make_world_state())

    assert action == WaitAction(seconds=1)


def test_plan_does_not_retry_on_failure():
    """
    Enforces the same boundary already established for GoalEvaluator:
    Planner detects planning failures but never retries internally.
    Retry/recovery policy belongs to the Agent.
    """
    client = FakeReasoningClient("not valid json")
    planner = Planner(reasoning_client=client)

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Do something"), make_world_state())

    assert len(client.calls) == 1


def test_plan_passes_screenshot_bytes_to_reasoning_client():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)
    world_state = make_world_state()

    planner.plan(Goal(objective="Wait"), world_state)

    _, image_bytes = client.calls[0]
    assert image_bytes == world_state.screenshot.image_bytes


def test_plan_includes_objective_in_prompt():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)
    goal = Goal(objective="Open Chrome and search for flights")

    planner.plan(goal, make_world_state())

    prompt, _ = client.calls[0]
    assert goal.objective in prompt


def test_plan_returns_click_element_action():
    client = FakeReasoningClient(json.dumps({"action": "CLICK_ELEMENT", "element": "Search"}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click search"), make_world_state())

    assert action == ClickElementAction(element="Search")


def test_plan_returns_type_into_element_action():
    client = FakeReasoningClient(
        json.dumps({"action": "TYPE_INTO_ELEMENT", "element": "Address bar", "text": "https://google.com"})
    )
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Navigate to Google"), make_world_state())

    assert action == TypeIntoElementAction(element="Address bar", text="https://google.com")


def test_plan_raises_on_click_element_missing_field():
    client = FakeReasoningClient(json.dumps({"action": "CLICK_ELEMENT"}))  # missing element
    planner = Planner(reasoning_client=client)

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Click something"), make_world_state())


def test_plan_prompt_includes_ui_elements_when_present():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)
    world_state = WorldState(
        captured_at=datetime.now(timezone.utc),
        ui_elements=(UIElementState(name="Search", control_type="Button", automation_id="", class_name=""),),
    )

    planner.plan(Goal(objective="Click search"), world_state)

    prompt, _ = client.calls[0]
    assert "Search" in prompt
    assert "CLICK_ELEMENT" in prompt


def test_plan_works_and_passes_no_image_bytes_when_screenshot_is_absent():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)
    world_state = WorldState(captured_at=datetime.now(timezone.utc))  # no screenshot

    action = planner.plan(Goal(objective="Wait"), world_state)

    assert action == WaitAction(seconds=1)
    _, image_bytes = client.calls[0]
    assert image_bytes is None
    prompt, _ = client.calls[0]
    assert "No screenshot was captured" in prompt


# ----------------------------------------------------------------------
# Structured selector parsing
# ----------------------------------------------------------------------


def test_plan_returns_click_element_action_with_selector():
    client = FakeReasoningClient(
        json.dumps(
            {
                "action": "CLICK_ELEMENT",
                "element": "Address bar",
                "selector": {
                    "control_type": "Edit",
                    "automation_id": "view_1012",
                    "class_name": "OmniboxViewViews",
                },
            }
        )
    )
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click the address bar"), make_world_state())

    assert action == ClickElementAction(
        element="Address bar",
        selector=ElementSelector(
            control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews"
        ),
    )


def test_plan_returns_type_into_element_action_with_selector():
    client = FakeReasoningClient(
        json.dumps(
            {
                "action": "TYPE_INTO_ELEMENT",
                "text": "https://www.google.com",
                "selector": {"control_type": "Edit", "automation_id": "view_1012"},
            }
        )
    )
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Navigate to Google"), make_world_state())

    assert action == TypeIntoElementAction(
        element="",
        text="https://www.google.com",
        selector=ElementSelector(control_type="Edit", automation_id="view_1012"),
    )


def test_plan_selector_without_element_name_still_parses():
    # Structured selector alone, no "element" label at all — must be
    # accepted, matching ElementSelector's own "at least one criterion"
    # rule rather than requiring a name for logging purposes.
    client = FakeReasoningClient(
        json.dumps({"action": "CLICK_ELEMENT", "selector": {"automation_id": "view_1012"}})
    )
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click it"), make_world_state())

    assert action == ClickElementAction(selector=ElementSelector(automation_id="view_1012"))


def test_plan_falls_back_to_element_name_when_selector_is_empty_dict():
    # An empty selector object is falsy in Python, so
    # _build_element_selector treats {} the same as "no selector was
    # given" and falls back to the bare element name - verified here
    # rather than assumed. (A selector with fields but zero criteria
    # set isn't reachable through JSON parsing this way; that case is
    # covered at the domain level by
    # test_element_selector_rejects_empty_criteria.)
    client = FakeReasoningClient(
        json.dumps({"action": "CLICK_ELEMENT", "element": "Search", "selector": {}})
    )
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click search"), make_world_state())
    assert action == ClickElementAction(element="Search")


def test_plan_raises_on_selector_with_unknown_field():
    client = FakeReasoningClient(
        json.dumps(
            {
                "action": "CLICK_ELEMENT",
                "selector": {"unexpected_field": "x", "automation_id": "view_1012"},
            }
        )
    )
    planner = Planner(reasoning_client=client)

    with pytest.raises(PlanningError):
        planner.plan(Goal(objective="Click it"), make_world_state())


def test_plan_click_element_still_works_with_bare_name_no_selector():
    # Original schema shape, unaffected by the new capability.
    client = FakeReasoningClient(json.dumps({"action": "CLICK_ELEMENT", "element": "Search"}))
    planner = Planner(reasoning_client=client)

    action = planner.plan(Goal(objective="Click search"), make_world_state())

    assert action == ClickElementAction(element="Search")
    assert action.selector is None


def test_plan_prompt_mentions_selector_schema():
    client = FakeReasoningClient(json.dumps({"action": "WAIT", "seconds": 1}))
    planner = Planner(reasoning_client=client)

    planner.plan(Goal(objective="Do something"), make_world_state())

    prompt, _ = client.calls[0]
    assert "selector" in prompt
    assert "automation_id" in prompt
