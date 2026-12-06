"""
Monte Carlo simulation of strategy orderings.

Why simulate at all? With independent routes the expected cost of an
ordering has a closed form (cost of each round times the probability of
reaching it) and simulation would be overkill. The case that needs it is
CORRELATED failure: "no internet" kills the web route and the install
route together, "app not installed" kills reuse and launch together.
Here each simulated world draws the shared conditions first, then every
route's outcome given them, so those correlations come out of the
sampling instead of a hand-derived formula.

Evidence is incorporated by rejection sampling: after a route has been
tried and failed, every simulated world in which that route would have
succeeded is discarded. What remains is a sample of the worlds consistent
with what actually happened, so the surviving routes are re-scored under
beliefs that already reflect the failure (a failed web route makes "no
internet" more likely, which lowers the install route too).

The ordering score has the same shape as the expected-cost recursion in
Shamoun & Sarne (2013): each round's cost is weighted by the probability
the search reaches that round. It borrows that structure, not their
optimality theorems, which assume a known value distribution and
broadcast queries that a desktop does not have.

Pure standard library, deterministic for a given seed, no I/O.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Collection, Mapping, Sequence

from reborn.domain.strategy import Strategy

MAX_EXACT_CANDIDATES = 6  # 6! = 720 orderings; above this a greedy order is used


@dataclass(frozen=True)
class SimulationConfig:
    """
    Tunables. The weights express how much you value things:
    success is worth `success_reward` points; every second of waiting
    costs `seconds_weight`; one full unit of user effort costs
    `effort_weight`. Defaults: a 60 s wait costs 3 points, a route that
    needs the user's full attention costs 20, success is worth 100.
    """

    trials: int = 4000
    success_reward: float = 100.0
    seconds_weight: float = 0.05
    effort_weight: float = 20.0
    seconds_sigma: float = 0.4  # lognormal spread of durations around their mean
    min_accepted: int = 300     # fewer surviving worlds than this -> don't trust the evidence
    max_draw_factor: int = 25   # give up rejection sampling after trials * this many draws
    seed: int | None = None

    def __post_init__(self) -> None:
        if self.trials < 1:
            raise ValueError("trials must be at least 1")
        if self.min_accepted < 1:
            raise ValueError("min_accepted must be at least 1")
        if self.seconds_sigma < 0:
            raise ValueError("seconds_sigma cannot be negative")
        if min(self.success_reward, self.seconds_weight, self.effort_weight) < 0:
            raise ValueError("reward and weights cannot be negative")


@dataclass(frozen=True)
class World:
    """One simulated reality: which shared conditions hold, whether each
    route would succeed in it, and how long each route would take."""

    held: Mapping[str, bool]
    succeeds: Mapping[str, bool]
    seconds: Mapping[str, float]


@dataclass(frozen=True)
class SampledWorlds:
    worlds: Sequence[World]
    used_evidence: bool  # True only if rejection sampling on observed failures was applied
    drawn: int           # raw draws needed (acceptance rate = len(worlds) / drawn)


@dataclass(frozen=True)
class OrderStats:
    order: tuple[str, ...]
    p_success: float
    mean_attempts: float
    mean_seconds: float
    mean_effort: float
    score: float


def validate_model(strategies: Sequence[Strategy], conditions: Mapping[str, float]) -> None:
    for name, p in conditions.items():
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"Condition {name!r} probability must be within [0, 1]")
    names = [s.name for s in strategies]
    if len(set(names)) != len(names):
        raise ValueError("Strategy names must be unique")
    for s in strategies:
        unknown = s.requires - conditions.keys()
        if unknown:
            raise ValueError(f"Strategy {s.name!r} requires unknown condition(s): {sorted(unknown)}")


def sample_world(
    strategies: Sequence[Strategy],
    conditions: Mapping[str, float],
    rng: random.Random,
    sigma: float,
) -> World:
    held = {name: rng.random() < p for name, p in conditions.items()}
    succeeds: dict[str, bool] = {}
    seconds: dict[str, float] = {}
    for s in strategies:
        draw = rng.random()  # always consumed, so worlds stay aligned across configurations
        succeeds[s.name] = all(held[c] for c in s.requires) and draw < s.p_success
        # lognormal with mean exactly 1 times the route's mean duration
        seconds[s.name] = s.mean_seconds * rng.lognormvariate(-0.5 * sigma * sigma, sigma)
    return World(held=held, succeeds=succeeds, seconds=seconds)


def sample_worlds(
    strategies: Sequence[Strategy],
    conditions: Mapping[str, float],
    observed_failures: Collection[str],
    config: SimulationConfig,
    rng: random.Random,
) -> SampledWorlds:
    """
    Draw worlds consistent with the observed failures. If the evidence is
    so unlikely under current beliefs that fewer than `min_accepted` worlds
    survive, the beliefs themselves are probably wrong; the function then
    falls back to unconditioned worlds and reports used_evidence=False
    rather than returning a tiny, noisy posterior.
    """
    validate_model(strategies, conditions)
    names = {s.name for s in strategies}
    failed = set(observed_failures) & names

    accepted: list[World] = []
    drawn = 0
    limit = config.trials * config.max_draw_factor
    while len(accepted) < config.trials and drawn < limit:
        world = sample_world(strategies, conditions, rng, config.seconds_sigma)
        drawn += 1
        if all(not world.succeeds[n] for n in failed):
            accepted.append(world)

    if failed and len(accepted) < config.min_accepted:
        fallback = [
            sample_world(strategies, conditions, rng, config.seconds_sigma)
            for _ in range(config.trials)
        ]
        return SampledWorlds(worlds=fallback, used_evidence=False, drawn=drawn)
    return SampledWorlds(worlds=accepted, used_evidence=bool(failed), drawn=drawn)


def evaluate_order(
    order: Sequence[Strategy], worlds: Sequence[World], config: SimulationConfig
) -> OrderStats:
    """Walk one ordering through every world: try routes in turn, stop at
    the first success, pay each attempted route's time and user effort."""
    n = len(worlds)
    wins = attempts = 0
    total_seconds = total_effort = 0.0
    for world in worlds:
        for s in order:
            attempts += 1
            total_seconds += world.seconds[s.name]
            total_effort += s.user_effort
            if world.succeeds[s.name]:
                wins += 1
                break
    p_success = wins / n
    mean_seconds = total_seconds / n
    mean_effort = total_effort / n
    score = (
        config.success_reward * p_success
        - config.seconds_weight * mean_seconds
        - config.effort_weight * mean_effort
    )
    return OrderStats(
        order=tuple(s.name for s in order),
        p_success=p_success,
        mean_attempts=attempts / n,
        mean_seconds=mean_seconds,
        mean_effort=mean_effort,
        score=score,
    )


def _candidate_orders(
    candidates: Sequence[Strategy], config: SimulationConfig
) -> list[list[Strategy]]:
    ordered = sorted(candidates, key=lambda s: s.name)  # deterministic enumeration
    if len(ordered) <= MAX_EXACT_CANDIDATES:
        return [list(p) for p in itertools.permutations(ordered)]

    def value_per_cost(s: Strategy) -> float:
        cost = s.mean_seconds * config.seconds_weight + s.user_effort * config.effort_weight
        return s.p_success / (cost + 1e-9)

    return [sorted(ordered, key=value_per_cost, reverse=True)]


def rank_orders(
    candidates: Sequence[Strategy], worlds: Sequence[World], config: SimulationConfig
) -> list[OrderStats]:
    """Score every ordering of `candidates` on the SAME worlds (common
    random numbers, so differences are not just sampling noise), best first."""
    if not candidates:
        return []
    stats = [evaluate_order(o, worlds, config) for o in _candidate_orders(candidates, config)]
    stats.sort(key=lambda s: (-s.score, s.order))
    return stats


def condition_probability(worlds: Sequence[World], condition: str) -> float:
    """Fraction of the sampled worlds in which `condition` holds. After
    evidence is applied this is the posterior belief in that condition."""
    return sum(1 for w in worlds if w.held[condition]) / len(worlds)
