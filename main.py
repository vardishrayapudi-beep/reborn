"""
Wires the full REBORN pipeline together and runs one Goal to
completion (or failure).

Usage:
    python main.py "Open Notepad"
    python main.py            # prompts for a goal

Requires GEMINI_API_KEY to be set in the environment. See README.md for
setup steps on Windows.

If the goal needs a specific app, REBORN first tries to get it open (reuse an
open window, launch it, open its web version, or - only with your explicit
approval - install it). Set REBORN_STRATEGIES=off to skip that step.
"""

import logging
import os
import sys
from pathlib import Path

from reborn.cli import parse_goal
from reborn.services.agent import Agent, MaxCyclesExceededError
from reborn.services.app_allowlist import DEFAULT_ALLOWED_APPS
from reborn.services.confirmation import ConsoleConfirmationGate
from reborn.services.execution_error import ExecutionError
from reborn.services.executor import Executor
from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from reborn.services.json_memory_store import JsonMemoryStore
from reborn.services.memory import Memory
from reborn.services.perception import Perception
from reborn.services.planner import Planner, PlanningError
from reborn.services.strategy_catalog import DEFAULT_CONDITIONS, StrategyCatalog
from reborn.services.strategy_engine import StrategyEngine, TargetUnavailableError
from reborn.services.strategy_selector import StrategySelector
from reborn.services.strategy_stats import StrategyOutcomeStore, StrategyStats
from reborn.services.target_resolver import TargetRegistry, TargetResolver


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


def strategies_enabled() -> bool:
    """On by default; REBORN_STRATEGIES=off (or 0/false/no) turns the target phase off."""
    return os.environ.get("REBORN_STRATEGIES", "on").strip().lower() not in {"0", "off", "false", "no"}


def build_agent(use_strategies: bool | None = None) -> Agent:
    if use_strategies is None:
        use_strategies = strategies_enabled()

    config = GeminiConfig()  # reads GEMINI_API_KEY from the environment
    reasoning_client = GeminiReasoningClient(config)
    memory = Memory(store=JsonMemoryStore())  # defaults to ~/.reborn/memory.jsonl
    perception = Perception()

    common = dict(
        goal_evaluator=GoalEvaluator(reasoning_client=reasoning_client),
        planner=Planner(reasoning_client=reasoning_client),
        max_cycles=25,
        max_evaluation_retries=3,
        memory=memory,
        max_consecutive_step_failures=3,
        retry_delay_seconds=1.0,  # backoff: 1s, 2s, ... between retries
    )

    if not use_strategies:
        return Agent(perception=perception, executor=Executor(), **common)

    # Curated apps from ~/.reborn/targets.json may name an executable; those
    # (and only those, plus the built-in apps) are allowed to be launched.
    registry = TargetRegistry.from_json()
    executor = Executor(allowed_apps={**DEFAULT_ALLOWED_APPS, **registry.allowed_apps()})
    outcome_store = StrategyOutcomeStore()  # ~/.reborn/strategy_outcomes.jsonl

    def catalog_provider() -> StrategyCatalog:
        # Rebuilt for every acquisition so what was learned in earlier runs is used now.
        return StrategyCatalog(
            stats=StrategyStats(outcome_store.load_all()),
            can_launch=executor.can_launch,
        )

    engine = StrategyEngine(
        perception=perception,
        executor=executor,
        selector=StrategySelector(DEFAULT_CONDITIONS),
        catalog_provider=catalog_provider,
        outcome_store=outcome_store,
        confirmation_gate=ConsoleConfirmationGate(),  # installs always ask first
    )
    return Agent(
        perception=perception,
        executor=executor,
        target_resolver=TargetResolver(reasoning_client, registry),
        strategy_engine=engine,
        **common,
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
    except TargetUnavailableError as exc:
        print(exc)  # already phrased as "could not open X automatically; tried ..."
    except MaxCyclesExceededError as exc:
        print(f"Agent gave up: {exc}")
    except (GoalEvaluationError, PlanningError, ExecutionError) as exc:
        print(f"Run failed: {type(exc).__name__}: {exc}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
