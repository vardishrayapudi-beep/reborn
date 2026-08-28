import json
from dataclasses import dataclass

from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.domain.world_state import WorldState
from reborn.services.memory_formatting import format_memories_for_prompt
from reborn.services.reasoning_client import ReasoningClient


@dataclass(frozen=True)
class GoalEvaluation:
    """
    Result of comparing a Goal against the current WorldState.

    completed: whether the WorldState satisfies the Goal's objective.
    reason: optional human-readable explanation, primarily for logging
            and debugging — not consumed for control flow.
    """

    completed: bool
    reason: str | None = None


class GoalEvaluationError(Exception):
    """
    Raised when GoalEvaluator cannot produce a valid evaluation —
    e.g. the reasoning client returned an unparseable or malformed
    response.

    Represents an evaluation *failure*, not a business decision
    about goal completion. GoalEvaluator never converts this into
    completed=False — doing so would let the Agent silently continue
    acting on an evaluation that was never actually made.

    Handling this failure (retry, abort, report) is the Agent's
    responsibility, not GoalEvaluator's. GoalEvaluator's only job is
    to evaluate; it has no retry policy and no opinion on what
    happens when evaluation can't be performed.
    """


class GoalEvaluator:
    """
    Compares a Goal's objective against the current WorldState to
    determine whether the goal has been satisfied.

    Owns completion logic exclusively. Does not plan, execute, or
    observe. Depends on an injected ReasoningClient rather than
    constructing one internally, so it can be tested with a fake.
    """

    def __init__(self, reasoning_client: ReasoningClient) -> None:
        self._reasoning_client = reasoning_client

    def evaluate(
        self,
        goal: Goal,
        world_state: WorldState,
        relevant_memories: list[MemoryRecord] | None = None,
    ) -> GoalEvaluation:
        prompt = self._build_prompt(goal, world_state, relevant_memories or [])
        try:
            raw_response = self._reasoning_client.complete(
                prompt, image_bytes=world_state.screenshot.image_bytes
            )
        except Exception as exc:
            raise GoalEvaluationError(f"ReasoningClient failed to respond: {exc}") from exc
        return self._parse_response(raw_response)

    def _build_prompt(
        self, goal: Goal, world_state: WorldState, relevant_memories: list[MemoryRecord]
    ) -> str:
        window_info = (
            f"Active window: '{world_state.active_window.title}' "
            f"({world_state.active_window.process_name})"
            if world_state.active_window
            else "Active window: unknown"
        )
        return (
            "You are evaluating whether a desktop task has been completed.\n"
            f"Goal: {goal.objective}\n"
            f"{window_info}\n"
            f"{format_memories_for_prompt(relevant_memories)}\n"
            "The accompanying screenshot shows the current desktop state.\n"
            'Respond ONLY with JSON: {"completed": bool, "reason": string}'
        )

    def _parse_response(self, raw_response: str) -> GoalEvaluation:
        try:
            data = json.loads(raw_response)
            return GoalEvaluation(completed=bool(data["completed"]), reason=data.get("reason"))
        except (json.JSONDecodeError, KeyError) as exc:
            raise GoalEvaluationError(
                f"ReasoningClient returned an unparseable response: {raw_response!r}"
            ) from exc
