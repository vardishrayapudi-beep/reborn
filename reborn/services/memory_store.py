from typing import Protocol

from reborn.domain.memory_record import MemoryRecord


class MemoryStore(Protocol):
    """
    Minimal storage interface for MemoryRecords. Deliberately just two
    operations — append a record, load everything — so any concrete
    storage backend (JSON file now, a database later, if ever
    genuinely needed) can implement it without this interface knowing
    anything about ranking, relevance, or how records get used.

    Ranking/relevance logic lives in Memory, not here — this interface
    is pure persistence, the same separation ReasoningClient keeps
    between "send a prompt, get text back" and what GoalEvaluator/
    Planner do with that text.
    """

    def append(self, record: MemoryRecord) -> None:
        ...

    def load_all(self) -> list[MemoryRecord]:
        ...
