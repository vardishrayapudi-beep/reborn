from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from reborn.domain.action import Action
from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.services.execution_error import ExecutionError
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from reborn.services.planner import Planner, PlanningError
from reborn.services.strategy_engine import TargetUnavailableError

if TYPE_CHECKING:
    # Executor and Perception pull in pyautogui/win32gui at import time,
    # which only exist on Windows with a display attached. Agent's own
    # orchestration logic has no such dependency, so these are imported
    # for type checking only — never evaluated at runtime. This keeps
    # Agent importable (and its control-flow tests runnable) on any
    # platform, even though the concrete collaborators it's wired to
    # at runtime are Windows-only.
    from reborn.services.executor import Executor
    from reborn.services.memory import Memory
    from reborn.services.perception import Perception
    from reborn.services.strategy_engine import StrategyEngine
    from reborn.services.target_resolver import TargetResolver

logger = logging.getLogger(__name__)

# Failure descriptions can embed raw LLM responses, which may be long.
# They are fed back into prompts and stored in memory, so cap their size.
_MAX_FAILURE_TEXT = 300


def _truncate(text: str, limit: int = _MAX_FAILURE_TEXT) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


@dataclass(frozen=True)
class AgentRunResult:
    """
    Outcome of a successful Agent run — returned only when the Goal
    was actually completed. Every other outcome (evaluation failure
    exhausted, repeated step failures, cycle budget exhausted) is a
    raised exception, not a return value, so failures can never be
    mistaken for success by a caller that forgets to check a flag.
    """

    cycles_run: int
    reason: str | None = None


class MaxCyclesExceededError(Exception):
    """
    Raised when the Agent exhausts its safety cycle budget without
    GoalEvaluator ever reporting completion.

    This is the hard stop that prevents a broken or unreachable goal
    from running the loop forever. It is a distinct failure mode from
    GoalEvaluationError/PlanningError/ExecutionError — those mean a
    single step failed; this means the loop as a whole never
    converged within its allotted budget.
    """


class Agent:
    """
    Owns the orchestration loop and nothing else.

    Coordinates Perception, GoalEvaluator, Planner, and Executor by
    calling their public interfaces in sequence. Contains no
    perception logic, no planning logic, and never touches pyautogui
    or any other automation library directly — those responsibilities
    stay in their owning components.

    The only behavior that belongs to the Agent itself:
    - the loop's control flow (observe -> evaluate -> plan -> execute -> repeat)
    - the retry policy around evaluation failures (with backoff)
    - the recovery policy around a failed step: a PlanningError or
      ExecutionError is fed back to the Planner as "this just failed"
      and the loop tries again next cycle, up to a consecutive-failure
      cap, after which the last error is raised
    - the safety cap that stops an unbounded run
    - (optional) running the target-acquisition phase before the loop:
      TargetResolver names the app a Goal needs, StrategyEngine gets it
      open by the best available route. Agent only sequences the two; the
      choosing, gating and verifying live in their own components.
    """

    # How many recent step failures are shown to the Planner. Kept small
    # so the prompt stays short; failures persist across successful
    # steps so the Planner doesn't repeat a mistake it already made.
    _RECENT_FAILURES_KEPT = 5

    def __init__(
        self,
        perception: Perception,
        goal_evaluator: GoalEvaluator,
        planner: Planner,
        executor: Executor,
        max_cycles: int = 25,
        max_evaluation_retries: int = 3,
        memory: Memory | None = None,
        memory_retrieval_limit: int = 5,
        max_consecutive_step_failures: int = 3,
        retry_delay_seconds: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        target_resolver: TargetResolver | None = None,
        strategy_engine: StrategyEngine | None = None,
    ) -> None:
        if (target_resolver is None) != (strategy_engine is None):
            raise ValueError("target_resolver and strategy_engine must be provided together")
        if max_cycles < 1:
            raise ValueError("max_cycles must be at least 1")
        if max_evaluation_retries < 1:
            raise ValueError("max_evaluation_retries must be at least 1")
        if max_consecutive_step_failures < 1:
            raise ValueError("max_consecutive_step_failures must be at least 1")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds cannot be negative")

        self._perception = perception
        self._goal_evaluator = goal_evaluator
        self._planner = planner
        self._executor = executor
        self._max_cycles = max_cycles
        self._max_evaluation_retries = max_evaluation_retries
        self._memory = memory
        self._memory_retrieval_limit = memory_retrieval_limit
        self._max_consecutive_step_failures = max_consecutive_step_failures
        self._retry_delay_seconds = retry_delay_seconds
        self._sleep = sleep
        self._target_resolver = target_resolver
        self._strategy_engine = strategy_engine

    def run(self, goal: Goal) -> AgentRunResult:
        logger.info("Starting run: goal=%r, max_cycles=%d", goal.objective, self._max_cycles)
        relevant_memories = (
            self._memory.retrieve_relevant(goal, limit=self._memory_retrieval_limit)
            if self._memory is not None
            else []
        )
        actions_taken: list[str] = []
        recent_failures: deque[str] = deque(maxlen=self._RECENT_FAILURES_KEPT)
        consecutive_failures = 0
        cycle = 0

        try:
            self._acquire_target(goal, actions_taken)

            for cycle in range(1, self._max_cycles + 1):
                world_state = self._perception.observe()

                evaluation = self._evaluate_with_retry(goal, world_state, relevant_memories)
                if evaluation.completed:
                    logger.info("Goal completed in %d cycle(s): %s", cycle, evaluation.reason)
                    self._remember(
                        goal,
                        completed=True,
                        reason=evaluation.reason,
                        cycles_run=cycle,
                        actions_taken=actions_taken,
                    )
                    return AgentRunResult(cycles_run=cycle, reason=evaluation.reason)

                logger.info("Cycle %d: goal not complete yet (%s)", cycle, evaluation.reason)

                action: Action | None = None
                try:
                    action = self._planner.plan(
                        goal,
                        world_state,
                        relevant_memories,
                        recent_failures=list(recent_failures),
                    )
                    logger.info("Cycle %d: planned %r", cycle, action)
                    self._executor.execute(action)
                except (PlanningError, ExecutionError) as exc:
                    consecutive_failures += 1
                    description = self._describe_failure(exc, action)
                    recent_failures.append(description)
                    if action is not None:
                        actions_taken.append(f"{action!r} [FAILED]")
                    logger.warning(
                        "Cycle %d: step failed (%d/%d consecutive): %s",
                        cycle,
                        consecutive_failures,
                        self._max_consecutive_step_failures,
                        description,
                    )
                    if consecutive_failures >= self._max_consecutive_step_failures:
                        raise
                    self._backoff(consecutive_failures)
                    continue

                consecutive_failures = 0
                actions_taken.append(repr(action))

            raise MaxCyclesExceededError(
                f"Goal not completed after {self._max_cycles} cycles: {goal.objective!r}"
            )
        except Exception as exc:
            logger.error(
                "Run failed after %d cycle(s): %s: %s",
                cycle,
                type(exc).__name__,
                _truncate(str(exc)),
            )
            self._remember(
                goal,
                completed=False,
                reason=_truncate(str(exc)),
                cycles_run=cycle,
                actions_taken=actions_taken,
            )
            raise

    def _acquire_target(self, goal: Goal, actions_taken: list[str]) -> None:
        if self._target_resolver is None or self._strategy_engine is None:
            return
        target = self._target_resolver.resolve(goal)
        if target is None:
            logger.info("Goal names no specific app; skipping target acquisition")
            return  # run exactly as before
        logger.info("Acquiring target %r", target.app_name)
        result = self._strategy_engine.acquire(goal, target)
        for attempt in result.attempts:
            outcome = "ok" if attempt.succeeded else "failed"
            actions_taken.append(f"strategy:{attempt.strategy}:{outcome}")
            logger.info(
                "Strategy %s %s in %.1fs%s",
                attempt.strategy,
                outcome,
                attempt.seconds,
                f" ({attempt.detail})" if attempt.detail else "",
            )
        if not result.acquired:
            raise TargetUnavailableError(result.reason)
        logger.info("Target acquired: %s", result.reason)

    @staticmethod
    def _describe_failure(exc: Exception, action: Action | None) -> str:
        if isinstance(exc, ExecutionError) and action is not None:
            text = f"Action {action!r} could not be executed: {exc}"
        else:
            text = f"Planning failed: {exc}"
        cause = exc.__cause__
        if cause is not None:
            text += f" (cause: {type(cause).__name__}: {cause})"
        return _truncate(text)

    def _backoff(self, attempt: int) -> None:
        """Waits retry_delay * 2^(attempt-1) seconds; no-op when the delay is 0."""
        if self._retry_delay_seconds > 0:
            self._sleep(self._retry_delay_seconds * 2 ** (attempt - 1))

    def _remember(
        self,
        goal: Goal,
        *,
        completed: bool,
        reason: str | None,
        cycles_run: int,
        actions_taken: list[str],
    ) -> None:
        if self._memory is None:
            return
        try:
            record = MemoryRecord(
                goal_objective=goal.objective,
                completed=completed,
                reason=reason,
                cycles_run=cycles_run,
                actions_taken=tuple(actions_taken),
                created_at=datetime.now(timezone.utc),
            )
            self._memory.store(record)
        except Exception:
            # Memory is a best-effort augmentation, not part of the
            # core correctness contract (requirement: Memory must not
            # become the reasoning engine, and by extension must not
            # become a new way for a run to fail). A disk write error
            # or similar here must never mask the real run outcome —
            # the original success/exception above still returns or
            # propagates unchanged either way. The failure is logged
            # (with traceback) rather than silently dropped.
            logger.exception("Failed to write memory record; continuing without it")

    def _evaluate_with_retry(self, goal: Goal, world_state, relevant_memories):
        last_error: GoalEvaluationError | None = None
        for attempt in range(1, self._max_evaluation_retries + 1):
            try:
                return self._goal_evaluator.evaluate(goal, world_state, relevant_memories)
            except GoalEvaluationError as exc:
                last_error = exc
                logger.warning(
                    "Evaluation attempt %d/%d failed: %s",
                    attempt,
                    self._max_evaluation_retries,
                    _truncate(str(exc)),
                )
                if attempt < self._max_evaluation_retries:
                    self._backoff(attempt)
        raise last_error
