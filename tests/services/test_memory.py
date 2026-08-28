from datetime import datetime, timedelta, timezone

from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.services.memory import Memory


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


class FakeStore:
    """In-memory MemoryStore test double — no filesystem involved."""

    def __init__(self, records=None):
        self._records = list(records or [])
        self.appended = []

    def append(self, record):
        self._records.append(record)
        self.appended.append(record)

    def load_all(self):
        return list(self._records)


def test_retrieve_relevant_returns_empty_list_when_store_is_empty():
    memory = Memory(store=FakeStore(records=[]))
    result = memory.retrieve_relevant(Goal(objective="Open Notepad"))
    assert result == []


def test_retrieve_relevant_prefers_textually_similar_records():
    notepad_record = make_record(goal_objective="Open Notepad")
    chrome_record = make_record(goal_objective="Open Chrome and search flights")
    store = FakeStore(records=[chrome_record, notepad_record])
    memory = Memory(store=store)

    result = memory.retrieve_relevant(Goal(objective="Open Notepad quickly"))

    assert notepad_record in result
    # The unrelated Chrome record should not be preferred over the
    # matching one when a genuinely relevant match exists.
    assert result[0] == notepad_record


def test_retrieve_relevant_falls_back_to_recency_when_nothing_matches():
    older = make_record(
        goal_objective="Completely unrelated task one",
        created_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    newer = make_record(
        goal_objective="Completely unrelated task two",
        created_at=datetime.now(timezone.utc),
    )
    store = FakeStore(records=[older, newer])
    memory = Memory(store=store)

    result = memory.retrieve_relevant(Goal(objective="Do something entirely different"))

    assert result[0] == newer  # most recent first, since no textual overlap exists


def test_retrieve_relevant_respects_limit():
    records = [make_record(goal_objective="Open Notepad") for _ in range(10)]
    store = FakeStore(records=records)
    memory = Memory(store=store)

    result = memory.retrieve_relevant(Goal(objective="Open Notepad"), limit=3)

    assert len(result) == 3


def test_store_delegates_to_underlying_memory_store():
    store = FakeStore()
    memory = Memory(store=store)
    record = make_record()

    memory.store(record)

    assert store.appended == [record]
