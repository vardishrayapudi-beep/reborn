import json
from typing import Protocol


class ReasoningClient(Protocol):
    """
    Minimal, provider-agnostic interface for sending a reasoning
    request and getting a text response back. Deliberately knows
    nothing about Goal, WorldState, GoalEvaluation, or Action —
    those are domain concepts owned by its callers, not by this
    interface. This keeps the same ReasoningClient reusable by both
    GoalEvaluator and Planner without coupling it to either.
    """

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        ...


class StubReasoningClient:
    """
    Placeholder ReasoningClient. Allows the pipeline to compile and
    run end-to-end before a real LLM integration exists. Always
    reports non-completion so the Agent loop falls through to
    Planner rather than falsely terminating.
    """

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        return json.dumps({
            "completed": False,
            "reason": "StubReasoningClient: real reasoning not yet implemented",
        })
