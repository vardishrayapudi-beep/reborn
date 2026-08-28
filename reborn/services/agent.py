from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.services.goal_evaluator import GoalEvaluationError, GoalEvaluator
from reborn.services.planner import Planner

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


@dataclass(frozen=True)
class AgentRunResult:
    """
    Outcome of a successful Agent run — returned only when the Goal
    was actually completed. Every other outcome (evaluation failure
    exhausted, planning failure, execution failure, cycle budget
    exhausted) is a raised exception, not a return value, so failures
    can never be mistaken for success by a caller that forgets to
    check a flag.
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
    - the retry policy around evaluation failures
    - the safety cap that stops an unbounded run
    """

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
    ) -> None:
        self._perception = perception
        self._goal_evaluator = goal_evaluator
        self._planner = planner
        self._executor = executor
        self._max_cycles = max_cycles
        self._max_evaluation_retries = max_evaluation_retries
        self._memory = memory
        self._memory_retrieval_limit = memory_retrieval_limit

    def run(self, goal: Goal) -> AgentRunResult:
        relevant_memories = (
            self._memory.retrieve_relevant(goal, limit=self._memory_retrieval_limit)
            if self._memory is not None
            else []
        )
        actions_taken: list[str] = []
        cycle = 0

        try:
            for cycle in range(1, self._max_cycles + 1):
                world_state = self._perception.observe()

                evaluation = self._evaluate_with_retry(goal, world_state, relevant_memories)
                if evaluation.completed:
                    self._remember(
                        goal,
                        completed=True,
                        reason=evaluation.reason,
                        cycles_run=cycle,
                        actions_taken=actions_taken,
                    )
                    return AgentRunResult(cycles_run=cycle, reason=evaluation.reason)

                action = self._planner.plan(goal, world_state, relevant_memories)
                self._executor.execute(action)
                actions_taken.append(repr(action))

            raise MaxCyclesExceededError(
                f"Goal not completed after {self._max_cycles} cycles: {goal.objective!r}"
            )
        except Exception as exc:
            self._remember(
                goal,
                completed=False,
                reason=str(exc),
                cycles_run=cycle,
                actions_taken=actions_taken,
            )
            raise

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
            # propagates unchanged either way. Surfacing *why* a write
            # failed is a logging concern, already tracked as a known
            # backlog item from Perception's implementation.
            pass

    def _evaluate_with_retry(self, goal: Goal, world_state, relevant_memories):
        last_error: GoalEvaluationError | None = None
        for _ in range(self._max_evaluation_retries):
            try:
                return self._goal_evaluator.evaluate(goal, world_state, relevant_memories)
            except GoalEvaluationError as exc:
                last_error = exc
        raise last_error
