from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Collection, Mapping, Sequence

from reborn.domain.strategy import Strategy
from reborn.services.strategy_simulator import (
    OrderStats,
    SimulationConfig,
    condition_probability,
    rank_orders,
    sample_worlds,
)


@dataclass(frozen=True)
class SelectorConfig:
    """
    min_success_probability is the satisficing floor: if even the best
    remaining ordering is less likely than this to reach the target, the
    selector stops and asks the human instead of burning more attempts
    (and user effort) on long shots.
    """

    min_success_probability: float = 0.30

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_success_probability <= 1.0:
            raise ValueError("min_success_probability must be within [0, 1]")


@dataclass(frozen=True)
class Decision:
    """
    Outcome of one selection round.

    strategy is None exactly when ask_user is True. `ranking` (best few
    orderings) and `condition_posteriors` explain the choice and are what
    to log when asking "why did it pick that?".
    """

    strategy: Strategy | None
    ask_user: bool
    reason: str
    ranking: tuple[OrderStats, ...] = ()
    used_evidence: bool = False
    condition_posteriors: Mapping[str, float] = field(default_factory=dict)


class StrategySelector:
    """
    Chooses which strategy to try next. Owns selection only: it never
    executes anything, never verifies results, and never asks anyone
    anything. Asking is expressed as a Decision for the caller to act on.

    Stateless between calls: everything it needs (what failed, what the
    human declined) is passed in, which keeps it trivially testable and
    makes every decision reproducible for a fixed seed.
    """

    def __init__(
        self,
        conditions: Mapping[str, float],
        simulation: SimulationConfig = SimulationConfig(),
        config: SelectorConfig = SelectorConfig(),
    ) -> None:
        self._conditions = dict(conditions)
        self._simulation = simulation
        self._config = config

    def choose(
        self,
        strategies: Sequence[Strategy],
        *,
        failed: Collection[str] = frozenset(),
        declined: Collection[str] = frozenset(),
        allow_irreversible: bool = False,
    ) -> Decision:
        names = {s.name for s in strategies}
        failed_set = set(failed) & names
        declined_set = set(declined) & names

        eligible = [
            s for s in strategies
            if s.name not in failed_set
            and s.name not in declined_set
            and (allow_irreversible or not s.irreversible)
        ]
        if not eligible:
            return Decision(
                strategy=None,
                ask_user=True,
                reason="No untried strategies remain that are allowed to run.",
            )

        # Simulate over ALL strategies (so shared conditions stay correlated),
        # conditioned on what has already failed; rank only the eligible ones.
        rng = random.Random(self._simulation.seed)
        sampled = sample_worlds(strategies, self._conditions, failed_set, self._simulation, rng)
        ranking = rank_orders(eligible, sampled.worlds, self._simulation)
        best = ranking[0]
        posteriors = {c: condition_probability(sampled.worlds, c) for c in self._conditions}
        top = tuple(ranking[:5])

        if best.p_success < self._config.min_success_probability:
            return Decision(
                strategy=None,
                ask_user=True,
                reason=(
                    f"Best remaining route reaches the target only "
                    f"{best.p_success:.0%} of the time (floor "
                    f"{self._config.min_success_probability:.0%})."
                ),
                ranking=top,
                used_evidence=sampled.used_evidence,
                condition_posteriors=posteriors,
            )

        first = next(s for s in eligible if s.name == best.order[0])
        return Decision(
            strategy=first,
            ask_user=False,
            reason=(
                f"Try {first.name} first: best order {' -> '.join(best.order)} "
                f"({best.p_success:.0%} overall, ~{best.mean_seconds:.0f}s, "
                f"score {best.score:.1f})."
            ),
            ranking=top,
            used_evidence=sampled.used_evidence,
            condition_posteriors=posteriors,
        )
