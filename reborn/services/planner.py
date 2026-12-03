import json
from typing import Callable

from reborn.domain.action import (
    Action,
    ClickAction,
    OpenAppAction,
    PressKeyAction,
    TypeAction,
    WaitAction,
)
from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.domain.world_state import WorldState
from reborn.services.memory_formatting import format_memories_for_prompt
from reborn.services.reasoning_client import ReasoningClient


class PlanningError(Exception):
    """
    Raised when Planner cannot produce a valid next Action — e.g. the
    reasoning client's response doesn't map to a known action type or
    is missing required fields.

    Represents a planning *failure*, not a legitimate planning
    decision. Planner never silently substitutes a default action
    (e.g. WAIT) in place of a failure — that would hide a broken
    reasoning response behind what looks like ordinary progress.

    Handling this failure (retry, abort, report) is the Agent's
    responsibility, not Planner's. Same boundary already established
    for GoalEvaluationError: the component that detects a failure is
    not the component that decides what to do about it.
    """


class Planner:
    """
    Produces exactly one next Action given a Goal and the current
    WorldState.

    Owns planning exclusively. Never executes, never judges goal
    completion. Never retries internally — replanning happens because
    the Agent calls plan() again next cycle with a freshly observed
    WorldState, not because Planner loops on its own.
    """

    _ACTION_BUILDERS: dict[str, Callable[[dict], Action]] = {
        "CLICK": lambda p: ClickAction(x=p["x"], y=p["y"]),
        "TYPE": lambda p: TypeAction(text=p["text"]),
        "PRESS_KEY": lambda p: PressKeyAction(key=p["key"]),
        "OPEN_APP": lambda p: OpenAppAction(app_name=p["app_name"]),
        "WAIT": lambda p: WaitAction(seconds=p["seconds"]),
    }

    def __init__(self, reasoning_client: ReasoningClient) -> None:
        self._reasoning_client = reasoning_client

    def plan(
        self,
        goal: Goal,
        world_state: WorldState,
        relevant_memories: list[MemoryRecord] | None = None,
        recent_failures: list[str] | None = None,
    ) -> Action:
        prompt = self._build_prompt(
            goal, world_state, relevant_memories or [], recent_failures or []
        )
        try:
            raw_response = self._reasoning_client.complete(
                prompt, image_bytes=world_state.screenshot.image_bytes
            )
        except Exception as exc:
            raise PlanningError(f"ReasoningClient failed to respond: {exc}") from exc
        return self._parse_response(raw_response)

    def _build_prompt(
        self,
        goal: Goal,
        world_state: WorldState,
        relevant_memories: list[MemoryRecord],
        recent_failures: list[str],
    ) -> str:
        window_info = (
            f"Active window: '{world_state.active_window.title}' "
            f"({world_state.active_window.process_name})"
            if world_state.active_window
            else "Active window: unknown"
        )
        # Feedback from earlier steps of THIS run that failed mechanically
        # or couldn't be planned. Empty (and therefore invisible) when
        # nothing has failed, so the prompt is unchanged in the normal case.
        failures_block = ""
        if recent_failures:
            failures_block = (
                "Earlier attempts in this run FAILED - do not repeat them; "
                "choose a different action:\n"
                + "\n".join(f"- {failure}" for failure in recent_failures)
                + "\n"
            )
        return (
            "You are planning the single next action toward a desktop task.\n"
            f"Goal: {goal.objective}\n"
            f"{window_info}\n"
            f"{format_memories_for_prompt(relevant_memories)}\n"
            f"{failures_block}"
            "The accompanying screenshot shows the current desktop state.\n"
            "Choose exactly ONE next action. Respond ONLY with JSON in one of "
            "these shapes:\n"
            '{"action": "CLICK", "x": int, "y": int}\n'
            '{"action": "TYPE", "text": string}\n'
            '{"action": "PRESS_KEY", "key": string}\n'
            '{"action": "OPEN_APP", "app_name": string}\n'
            '{"action": "WAIT", "seconds": number}'
        )

    def _parse_response(self, raw_response: str) -> Action:
        try:
            data = json.loads(raw_response)
            builder = self._ACTION_BUILDERS[data["action"]]
            return builder(data)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise PlanningError(
                f"ReasoningClient returned an unplannable response: {raw_response!r}"
            ) from exc
