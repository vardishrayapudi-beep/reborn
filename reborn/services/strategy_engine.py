from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable

from reborn.domain.goal import Goal
from reborn.domain.strategy import StrategyOutcome
from reborn.domain.target import Target
from reborn.services.execution_error import ExecutionError
from reborn.services.strategy_catalog import StrategyCatalog
from reborn.services.strategy_selector import StrategySelector
from reborn.services.strategy_stats import StrategyOutcomeStore

if TYPE_CHECKING:
    # Same reason as in Agent: Executor and Perception import Windows-only
    # libraries at import time. The engine only calls observe() / execute(),
    # so it stays importable (and testable) anywhere.
    from reborn.services.confirmation import ConfirmationGate
    from reborn.services.executor import Executor
    from reborn.services.perception import Perception

logger = logging.getLogger(__name__)


class TargetUnavailableError(Exception):
    """
    Raised (by Agent) when no strategy could get the target open: every
    allowed route failed, the human declined the irreversible ones, or the
    odds of the remaining routes fell below the satisficing floor. The
    message lists what was tried, so it doubles as the "please do this
    yourself" message for the user.
    """


@dataclass(frozen=True)
class AttemptRecord:
    strategy: str
    succeeded: bool
    seconds: float
    detail: str | None = None


@dataclass(frozen=True)
class AcquisitionResult:
    acquired: bool
    reason: str
    strategy: str | None = None  # the route that worked; None if none was needed or none worked
    attempts: tuple[AttemptRecord, ...] = ()


class StrategyEngine:
    """
    Gets a Target open by trying strategies one at a time, best first.

    Loop: choose (StrategySelector) -> gate (irreversible only) -> execute
    (Executor) -> verify (fresh Perception, window match) -> record the
    outcome -> repeat with that route marked failed. Each pass marks one
    strategy failed or declined, so the loop always terminates.

    Division of labour, same as the rest of REBORN: the selector decides,
    the executor acts, perception observes, and success is judged from a
    FRESH observation, never from "the actions did not raise".

    Safety rule enforced here, in code rather than in the score: an
    irreversible strategy never runs unless a ConfirmationGate approves it.
    With no gate configured, irreversible strategies are not even offered
    to the selector.
    """

    def __init__(
        self,
        perception: Perception,
        executor: Executor,
        selector: StrategySelector,
        catalog_provider: Callable[[], StrategyCatalog] = StrategyCatalog,
        outcome_store: StrategyOutcomeStore | None = None,
        confirmation_gate: ConfirmationGate | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._perception = perception
        self._executor = executor
        self._selector = selector
        self._catalog_provider = catalog_provider
        self._outcome_store = outcome_store
        self._gate = confirmation_gate
        self._clock = clock

    def acquire(self, goal: Goal, target: Target) -> AcquisitionResult:
        if target.matches(self._perception.observe().active_window):
            return AcquisitionResult(
                acquired=True, reason=f"{target.app_name} is already in the foreground."
            )

        strategies = self._catalog_provider().build(target)
        failed: set[str] = set()
        declined: set[str] = set()
        attempts: list[AttemptRecord] = []

        for _ in range(len(strategies) + 1):  # hard bound: each pass retires a strategy
            decision = self._selector.choose(
                strategies,
                failed=failed,
                declined=declined,
                allow_irreversible=self._gate is not None,
            )
            logger.info("Strategy decision: %s", decision.reason)
            if decision.strategy is None:
                return AcquisitionResult(
                    acquired=False,
                    reason=self._explain_failure(target, attempts, decision.reason),
                    attempts=tuple(attempts),
                )

            strategy = decision.strategy
            if strategy.irreversible and not (self._gate and self._gate.confirm(strategy, goal)):
                logger.info("Irreversible strategy %s was not approved", strategy.name)
                declined.add(strategy.name)
                continue

            started = self._clock()
            detail: str | None = None
            try:
                for action in strategy.actions:
                    self._executor.execute(action)
                succeeded = target.matches(self._perception.observe().active_window)
                if not succeeded:
                    detail = "actions ran but the target window did not appear"
            except ExecutionError as exc:
                succeeded = False
                detail = str(exc)
            seconds = self._clock() - started

            attempts.append(AttemptRecord(strategy.name, succeeded, seconds, detail))
            self._record(strategy.kind, target, succeeded, seconds)
            if succeeded:
                return AcquisitionResult(
                    acquired=True,
                    reason=f"{target.app_name} opened via {strategy.name}.",
                    strategy=strategy.name,
                    attempts=tuple(attempts),
                )
            failed.add(strategy.name)

        return AcquisitionResult(
            acquired=False,
            reason=self._explain_failure(target, attempts, "Attempt limit reached."),
            attempts=tuple(attempts),
        )

    def _record(self, kind, target: Target, succeeded: bool, seconds: float) -> None:
        if self._outcome_store is None:
            return
        try:
            self._outcome_store.append(
                StrategyOutcome(
                    kind=kind,
                    app_name=target.app_name,
                    succeeded=succeeded,
                    seconds=seconds,
                    created_at=datetime.now(timezone.utc),
                )
            )
        except Exception:
            # Learning is best-effort, like Memory: a disk error must never
            # change the outcome of the run itself. It is logged, not silent.
            logger.warning("Could not record strategy outcome", exc_info=True)

    @staticmethod
    def _explain_failure(target: Target, attempts: list[AttemptRecord], why: str) -> str:
        tried = ", ".join(
            f"{a.strategy} ({'ok' if a.succeeded else 'failed'})" for a in attempts
        ) or "nothing"
        return f"Could not get '{target.app_name}' open automatically. Tried: {tried}. {why}"
