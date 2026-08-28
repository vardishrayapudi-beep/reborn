from datetime import datetime, timezone
from dataclasses import FrozenInstanceError

import pytest

from reborn.domain.memory_record import MemoryRecord


def make_record(**overrides) -> MemoryRecord:
    defaults = dict(
        goal_objective="Open Notepad",
        completed=True,
        reason="Notepad is open",
        cycles_run=2,
        actions_taken=("OpenAppAction(app_name='notepad.exe')",),
        created_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return MemoryRecord(**defaults)


def test_memory_record_rejects_empty_goal_objective():
    with pytest.raises(ValueError):
        make_record(goal_objective="")


def test_memory_record_accepts_valid_data():
    record = make_record()
    assert record.goal_objective == "Open Notepad"
    assert record.completed is True


def test_memory_record_is_immutable():
    record = make_record()
    with pytest.raises(FrozenInstanceError):
        record.completed = False


def test_memory_record_allows_none_reason():
    record = make_record(reason=None)
    assert record.reason is None
