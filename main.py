"""
Wires the full REBORN pipeline together and runs one Goal to
completion (or failure).

Requires GEMINI_API_KEY to be set in the environment. See README/setup
notes for how to set it on Windows.
"""

from reborn.domain.goal import Goal
from reborn.services.agent import Agent, MaxCyclesExceededError
from reborn.services.execution_error import ExecutionError
from reborn.services.executor import Executor
from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from reborn.services.json_memory_store import JsonMemoryStore
from reborn.services.memory import Memory
from reborn.services.perception import Perception
from reborn.services.planner import Planner, PlanningError


def build_agent() -> Agent:
    config = GeminiConfig()  # reads GEMINI_API_KEY from the environment
    reasoning_client = GeminiReasoningClient(config)
    memory = Memory(store=JsonMemoryStore())  # defaults to ~/.reborn/memory.jsonl
    return Agent(
        perception=Perception(),
        goal_evaluator=GoalEvaluator(reasoning_client=reasoning_client),
        planner=Planner(reasoning_client=reasoning_client),
        executor=Executor(),
        max_cycles=25,
        max_evaluation_retries=3,
        memory=memory,
    )


def main() -> None:
    agent = build_agent()
    goal = Goal(objective="Open Notepad")

    try:
        result = agent.run(goal)
        print(f"Goal completed in {result.cycles_run} cycles. Reason: {result.reason}")
    except MaxCyclesExceededError as exc:
        print(f"Agent gave up: {exc}")
    except (GoalEvaluationError, PlanningError, ExecutionError) as exc:
        print(f"Run failed: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
