from datetime import datetime, timezone

from reborn.domain.memory_record import MemoryRecord
from reborn.services.memory_formatting import format_memories_for_prompt


def make_record(**overrides) -> MemoryRecord:
    defaults = dict(
        goal_objective="Open Notepad",
        completed=True,
        reason="Notepad is open",
        cycles_run=2,
        actions_taken=(),
        created_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return MemoryRecord(**defaults)


def test_format_empty_memories_returns_placeholder_text():
    result = format_memories_for_prompt([])
    assert "No relevant past experience" in result


def test_format_includes_goal_objective_and_outcome():
    record = make_record(goal_objective="Open Notepad", completed=True)
    result = format_memories_for_prompt([record])
    assert "Open Notepad" in result
    assert "succeeded" in result


def test_format_includes_failure_outcome():
    record = make_record(completed=False, reason="app crashed")
    result = format_memories_for_prompt([record])
    assert "failed" in result
    assert "app crashed" in result


def test_format_states_worldstate_is_authoritative():
    """
    Directly enforces the WorldState-over-Memory rule already stated
    on WorldState itself — this prompt text is where that rule
    actually reaches the model.
    """
    result = format_memories_for_prompt([make_record()])
    assert "authoritative" in result.lower()


def test_format_handles_multiple_records():
    records = [
        make_record(goal_objective="Open Notepad"),
        make_record(goal_objective="Open Chrome"),
    ]
    result = format_memories_for_prompt(records)
    assert "Open Notepad" in result
    assert "Open Chrome" in result
