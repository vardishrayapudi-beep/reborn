import json
from datetime import datetime, timezone

import pytest

from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.domain.world_state import UIElementState, WorldState
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from tests.services.conftest import FakeReasoningClient, make_world_state


def test_evaluate_returns_completed_true():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "Done"}))
    evaluator = GoalEvaluator(reasoning_client=client)

    result = evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())

    assert result.completed is True
    assert result.reason == "Done"


def test_evaluate_returns_completed_false():
    client = FakeReasoningClient(json.dumps({"completed": False, "reason": "Not yet"}))
    evaluator = GoalEvaluator(reasoning_client=client)

    result = evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())

    assert result.completed is False
    assert result.reason == "Not yet"


def test_evaluate_raises_on_malformed_json():
    evaluator = GoalEvaluator(reasoning_client=FakeReasoningClient("not valid json"))

    with pytest.raises(GoalEvaluationError):
        evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())


def test_evaluate_raises_on_missing_completed_key():
    client = FakeReasoningClient(json.dumps({"reason": "no completed key"}))
    evaluator = GoalEvaluator(reasoning_client=client)

    with pytest.raises(GoalEvaluationError):
        evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())


def test_evaluate_passes_screenshot_bytes_to_reasoning_client():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)
    world_state = make_world_state()

    evaluator.evaluate(Goal(objective="Open Notepad"), world_state)

    _, image_bytes = client.calls[0]
    assert image_bytes == world_state.screenshot.image_bytes


def test_evaluate_includes_objective_in_prompt():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)
    goal = Goal(objective="Open Notepad and type hello")

    evaluator.evaluate(goal, make_world_state())

    prompt, _ = client.calls[0]
    assert goal.objective in prompt


def test_evaluate_raises_when_reasoning_client_call_itself_fails():
    class BrokenReasoningClient:
        def complete(self, prompt, image_bytes=None):
            raise ConnectionError("network unreachable")

    evaluator = GoalEvaluator(reasoning_client=BrokenReasoningClient())

    with pytest.raises(GoalEvaluationError):
        evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())


def test_evaluate_includes_memory_context_in_prompt_when_provided():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)
    past_record = MemoryRecord(
        goal_objective="Open Notepad",
        completed=True,
        reason="worked last time",
        cycles_run=2,
        actions_taken=(),
        created_at=datetime.now(timezone.utc),
    )

    evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state(), [past_record])

    prompt, _ = client.calls[0]
    assert "worked last time" in prompt


def test_evaluate_works_without_memory_argument():
    """relevant_memories is optional — existing callers that omit it still work."""
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)

    result = evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())

    assert result.completed is True


def test_evaluate_does_not_retry_on_failure():
    """
    Enforces the architectural rule that GoalEvaluator owns evaluation
    only, never retry/recovery policy. That responsibility belongs to
    the Agent. If GoalEvaluator ever grows an internal retry loop,
    this test should fail.
    """
    client = FakeReasoningClient("not valid json")
    evaluator = GoalEvaluator(reasoning_client=client)

    with pytest.raises(GoalEvaluationError):
        evaluator.evaluate(Goal(objective="Open Notepad"), make_world_state())

    assert len(client.calls) == 1


def test_evaluate_works_and_passes_no_image_bytes_when_screenshot_is_absent():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)
    world_state = WorldState(captured_at=datetime.now(timezone.utc))  # no screenshot

    result = evaluator.evaluate(Goal(objective="Open Notepad"), world_state)

    assert result.completed is True
    _, image_bytes = client.calls[0]
    assert image_bytes is None
    prompt, _ = client.calls[0]
    assert "No screenshot was captured" in prompt


def test_evaluate_prompt_includes_ui_elements_when_present():
    client = FakeReasoningClient(json.dumps({"completed": True, "reason": "ok"}))
    evaluator = GoalEvaluator(reasoning_client=client)
    world_state = WorldState(
        captured_at=datetime.now(timezone.utc),
        ui_elements=(
            UIElementState(name="", control_type="Edit", automation_id="addressbar", class_name=""),
        ),
    )

    evaluator.evaluate(Goal(objective="Navigate to Google"), world_state)

    prompt, _ = client.calls[0]
    assert "addressbar" in prompt
