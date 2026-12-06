"""
Offline Monte Carlo evaluation of whole decision POLICIES.

The selector ranks routes using what it *believes*. This module asks the
harder question: how does that policy do when the real world differs from
those beliefs? Each episode draws a "true" world (possibly with different
condition probabilities than the selector assumes), lets a policy pick
routes adaptively against it, and records success, time and effort. Every
policy faces the SAME sequence of true worlds, so differences between
policies are not luck of the draw.

Nothing here touches a desktop, an LLM, or the disk.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from reborn.domain.strategy import Strategy
from reborn.services.strategy_selector import StrategySelector
from reborn.services.strategy_simulator import SimulationConfig, sample_world, validate_model

# A policy sees the strategies it believes in and the names that have failed,
# and returns the next strategy to try, or None to stop and ask the human.
Policy = Callable[[Sequence[Strategy], frozenset[str]], Strategy | None]


@dataclass(frozen=True)
class PolicyReport:
    name: str
    episodes: int
    success_rate: float
    mean_seconds: float
    mean_effort: float
    mean_score: float


def selector_policy(selector: StrategySelector, allow_irreversible: bool = True) -> Policy:
    def policy(strategies: Sequence[Strategy], failed: frozenset[str]) -> Strategy | None:
        return selector.choose(
            strategies, failed=failed, allow_irreversible=allow_irreversible
        ).strategy

    return policy


def fixed_order_policy(order: Sequence[str]) -> Policy:
    """Baseline: always the first not-yet-failed name in a hard-coded order."""

    def policy(strategies: Sequence[Strategy], failed: frozenset[str]) -> Strategy | None:
        by_name = {s.name: s for s in strategies}
        for name in order:
            if name in by_name and name not in failed:
                return by_name[name]
        return None

    return policy


def evaluate_policy(
    name: str,
    policy: Policy,
    believed: Sequence[Strategy],
    truth: Sequence[Strategy],
    true_conditions: Mapping[str, float],
    episodes: int,
    config: SimulationConfig,
    seed: int = 0,
) -> PolicyReport:
    """
    Run `episodes` independent episodes. `believed` is what the policy is
    shown; `truth` (same names) and `true_conditions` generate the outcomes.
    Episode i always uses the same true world whatever the policy, so
    reports for different policies are directly comparable.
    """
    if episodes < 1:
        raise ValueError("episodes must be at least 1")
    validate_model(truth, true_conditions)
    truth_by_name = {s.name: s for s in truth}
    if {s.name for s in believed} != truth_by_name.keys():
        raise ValueError("believed and truth must describe the same strategy names")

    successes = 0
    total_seconds = total_effort = total_score = 0.0
    for i in range(episodes):
        world = sample_world(
            truth, true_conditions, random.Random(seed * 1_000_003 + i), config.seconds_sigma
        )
        failed: frozenset[str] = frozenset()
        seconds = effort = 0.0
        success = False
        while True:
            chosen = policy(believed, failed)
            if chosen is None or chosen.name in failed:
                break  # stopped to ask the human (or a buggy policy repeated itself)
            seconds += world.seconds[chosen.name]
            effort += truth_by_name[chosen.name].user_effort
            if world.succeeds[chosen.name]:
                success = True
                break
            failed = failed | {chosen.name}

        successes += success
        total_seconds += seconds
        total_effort += effort
        total_score += (
            (config.success_reward if success else 0.0)
            - config.seconds_weight * seconds
            - config.effort_weight * effort
        )

    return PolicyReport(
        name=name,
        episodes=episodes,
        success_rate=successes / episodes,
        mean_seconds=total_seconds / episodes,
        mean_effort=total_effort / episodes,
        mean_score=total_score / episodes,
    )
