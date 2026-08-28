from dataclasses import dataclass


@dataclass(frozen=True)
class Goal:
    """
    Represents what the user wants to achieve.

    Goal is a pure data contract: no execution steps, no
    coordinates, no UI logic, no business logic, and no
    completion criteria. Completion is judged by GoalEvaluator,
    which compares this objective directly against WorldState.

    Immutable by design — a changed intent produces a new Goal
    via the Intent Interpreter, never a mutation of this one.
    """

    objective: str

    def __post_init__(self) -> None:
        if not self.objective.strip():
            raise ValueError("Goal objective cannot be empty")
