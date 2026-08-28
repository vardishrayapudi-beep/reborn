from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class MemoryRecord:
    """
    A record of one completed or failed Agent run, persisted so future
    runs can draw on past experience.

    Deliberately textual/structured, not visual: no screenshot is
    stored here. Perception can always produce a fresh one when
    needed, and screenshots are large — storing them by default would
    make Memory a slow, bloated store for little benefit (see project
    requirement to avoid storing raw screenshots by default).

    Immutable, like every other domain model in this codebase (Goal,
    WorldState, Action) — a MemoryRecord represents something that
    already happened; it should never be edited after the fact.
    """

    goal_objective: str
    completed: bool
    reason: str | None
    cycles_run: int
    actions_taken: tuple[str, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.goal_objective.strip():
            raise ValueError("MemoryRecord goal_objective cannot be empty")
