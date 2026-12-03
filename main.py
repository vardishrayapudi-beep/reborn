"""
Wires the full REBORN pipeline together and runs one Goal to
completion (or failure).

Usage:
    python main.py "Open Notepad"
    python main.py            # prompts for a goal

Requires GEMINI_API_KEY to be set in the environment. See README.md for
setup steps on Windows.
"""

import logging
import os
import sys
from pathlib import Path

from reborn.cli import parse_goal
from reborn.services.agent import Agent, MaxCyclesExceededError
from reborn.services.execution_error import ExecutionError
from reborn.services.executor import Executor
from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from reborn.services.json_memory_store import JsonMemoryStore
from reborn.services.memory import Memory
from reborn.services.perception import Perception
from reborn.services.planner import Planner, PlanningError


def configure_logging() -> None:
    """
    Logs to the console and to ~/.reborn/reborn.log. Level comes from the
    REBORN_LOG_LEVEL environment variable (default INFO; use DEBUG for more).
    """
    level = os.environ.get("REBORN_LOG_LEVEL", "INFO").upper()
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        log_path = Path.home() / ".reborn" / "reborn.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    except OSError:
        pass  # console logging alone is fine; don't fail startup over a log file
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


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
        max_consecutive_step_failures=3,
        retry_delay_seconds=1.0,  # backoff: 1s, 2s, ... between retries
    )


def main(argv: list[str] | None = None) -> int:
    configure_logging()

    try:
        goal = parse_goal(sys.argv[1:] if argv is None else argv)
    except (ValueError, EOFError):
        print("No goal given. Example: python main.py \"Open Notepad\"")
        return 2

    agent = build_agent()

    try:
        result = agent.run(goal)
        print(f"Goal completed in {result.cycles_run} cycles. Reason: {result.reason}")
        return 0
    except MaxCyclesExceededError as exc:
        print(f"Agent gave up: {exc}")
    except (GoalEvaluationError, PlanningError, ExecutionError) as exc:
        print(f"Run failed: {type(exc).__name__}: {exc}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
