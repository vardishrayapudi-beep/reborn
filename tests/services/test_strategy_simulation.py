import random
import statistics

import pytest

from reborn.domain.action import WaitAction
from reborn.domain.strategy import Strategy, StrategyKind
from reborn.services.policy_evaluation import (
    evaluate_policy,
    fixed_order_policy,
    selector_policy,
)
from reborn.services.strategy_selector import SelectorConfig, StrategySelector
from reborn.services.strategy_simulator import (
    SimulationConfig,
    condition_probability,
    rank_orders,
    sample_world,
    sample_worlds,
    validate_model,
)


def strat(name, p, secs=5.0, effort=0.0, requires=(), irreversible=False):
    return Strategy(
        name=name,
        kind=StrategyKind.LAUNCH_LOCAL,
        actions=(WaitAction(1.0),),
        p_success=p,
        mean_seconds=secs,
        user_effort=effort,
        irreversible=irreversible,
        requires=frozenset(requires),
    )


CFG = SimulationConfig(trials=3000, seed=7)


# --- simulator -------------------------------------------------------------


def test_same_seed_gives_identical_results():
    strategies = [strat("a", 0.6), strat("b", 0.7, secs=9)]
    r1 = rank_orders(strategies, sample_worlds(strategies, {}, [], CFG, random.Random(1)).worlds, CFG)
    r2 = rank_orders(strategies, sample_worlds(strategies, {}, [], CFG, random.Random(1)).worlds, CFG)
    assert r1 == r2


def test_cheap_likely_route_goes_first():
    strategies = [strat("slow", 0.9, secs=60, effort=0.5), strat("fast", 0.9, secs=2)]
    worlds = sample_worlds(strategies, {}, [], CFG, random.Random(1)).worlds
    assert rank_orders(strategies, worlds, CFG)[0].order[0] == "fast"


def test_sampled_durations_have_the_requested_mean():
    s = strat("a", 0.5, secs=10.0)
    rng = random.Random(3)
    durations = [sample_world([s], {}, rng, 0.4).seconds["a"] for _ in range(20000)]
    assert statistics.mean(durations) == pytest.approx(10.0, rel=0.05)


def test_unknown_condition_and_duplicate_names_are_rejected():
    with pytest.raises(ValueError, match="unknown condition"):
        validate_model([strat("a", 0.5, requires={"wifi"})], {"internet": 0.9})
    with pytest.raises(ValueError, match="unique"):
        validate_model([strat("a", 0.5), strat("a", 0.6)], {})
    with pytest.raises(ValueError):
        validate_model([strat("a", 0.5)], {"internet": 1.5})


def test_a_failed_route_lowers_belief_in_the_shared_condition():
    web = strat("web", 0.95, requires={"internet"})
    conditions = {"internet": 0.9}
    prior = condition_probability(
        sample_worlds([web], conditions, [], CFG, random.Random(1)).worlds, "internet"
    )
    sampled = sample_worlds([web], conditions, ["web"], CFG, random.Random(1))
    posterior = condition_probability(sampled.worlds, "internet")
    assert sampled.used_evidence
    assert prior == pytest.approx(0.9, abs=0.03)
    # exact value: 0.9*0.05 / (0.9*0.05 + 0.1) = 0.31
    assert posterior == pytest.approx(0.31, abs=0.04)


def test_correlated_failure_changes_which_route_is_best():
    """The case that justifies simulation. Web and install both need the
    internet. Ignoring that, install looks better than the local route; once
    web has failed, 'no internet' is the likely explanation and local wins."""
    conditions = {"internet": 0.8}
    web = strat("web", 0.95, secs=5, requires={"internet"})
    install = strat("install", 0.95, secs=20, effort=0.5, requires={"internet"})
    local = strat("local", 0.5, secs=20, effort=0.5)
    everything = [web, install, local]

    naive_worlds = sample_worlds(everything, conditions, [], CFG, random.Random(2)).worlds
    naive_best = rank_orders([install, local], naive_worlds, CFG)[0]

    informed = sample_worlds(everything, conditions, ["web"], CFG, random.Random(2))
    informed_best = rank_orders([install, local], informed.worlds, CFG)[0]

    assert naive_best.order[0] == "install"
    assert informed_best.order[0] == "local"


def test_impossible_evidence_falls_back_instead_of_crashing():
    certain = strat("certain", 1.0)  # can never fail, so "it failed" is impossible
    sampled = sample_worlds([certain], {}, ["certain"], CFG, random.Random(1))
    assert not sampled.used_evidence
    assert len(sampled.worlds) == CFG.trials


def test_many_candidates_use_a_single_greedy_order():
    many = [strat(f"s{i}", 0.5, secs=1 + i) for i in range(8)]  # 8 > 6 -> no 40k permutations
    worlds = sample_worlds(many, {}, [], CFG, random.Random(1)).worlds
    ranking = rank_orders(many, worlds, CFG)
    assert len(ranking) == 1 and len(ranking[0].order) == 8


# --- selector --------------------------------------------------------------


def test_selector_asks_when_nothing_is_eligible():
    selector = StrategySelector({}, CFG)
    decision = selector.choose([strat("a", 0.9)], failed={"a"})
    assert decision.ask_user and decision.strategy is None


def test_selector_never_offers_irreversible_routes_unless_allowed():
    selector = StrategySelector({}, CFG)
    strategies = [strat("safe", 0.5, secs=5), strat("install", 0.99, secs=1, irreversible=True)]
    assert selector.choose(strategies, allow_irreversible=False).strategy.name == "safe"
    assert selector.choose(strategies, allow_irreversible=True).strategy.name == "install"


def test_selector_skips_declined_routes_without_treating_them_as_evidence():
    selector = StrategySelector({"internet": 0.9}, CFG)
    web = strat("web", 0.9, requires={"internet"})
    local = strat("local", 0.5)
    decision = selector.choose([web, local], declined={"web"})
    assert decision.strategy.name == "local"
    assert not decision.used_evidence  # a refusal says nothing about the world


def test_selector_asks_when_the_best_route_is_a_long_shot():
    selector = StrategySelector({}, CFG, SelectorConfig(min_success_probability=0.3))
    decision = selector.choose([strat("longshot", 0.1)])
    assert decision.ask_user and decision.strategy is None
    assert "10%" in decision.reason or "9%" in decision.reason or "11%" in decision.reason


def test_selector_explains_a_normal_choice():
    selector = StrategySelector({}, CFG)
    decision = selector.choose([strat("a", 0.9)])
    assert decision.strategy.name == "a" and not decision.ask_user
    assert decision.ranking and "a" in decision.reason


# --- offline policy evaluation ---------------------------------------------


def _world():
    conditions = {"internet": 0.9, "installed": 0.8}
    strategies = [
        strat("launch", 0.92, secs=4, requires={"installed"}),
        strat("web", 0.85, secs=10, effort=0.3, requires={"internet"}),
        strat("install", 0.85, secs=90, effort=0.6, requires={"internet"}),
    ]
    return conditions, strategies


def test_selector_beats_a_deliberately_bad_fixed_order_in_its_own_world():
    conditions, strategies = _world()
    cfg = SimulationConfig(trials=400, seed=5)
    selector = StrategySelector(conditions, cfg)
    args = dict(believed=strategies, truth=strategies, true_conditions=conditions,
                episodes=150, config=cfg, seed=11)
    smart = evaluate_policy("selector", selector_policy(selector), **args)
    bad = evaluate_policy("bad", fixed_order_policy(["install", "web", "launch"]), **args)
    assert smart.mean_score > bad.mean_score
    assert smart.mean_seconds < bad.mean_seconds


def test_same_policy_and_seed_reproduce_the_same_report():
    conditions, strategies = _world()
    cfg = SimulationConfig(trials=200, seed=1)
    args = dict(believed=strategies, truth=strategies, true_conditions=conditions,
                episodes=40, config=cfg, seed=3)
    policy = fixed_order_policy(["launch", "web", "install"])
    assert evaluate_policy("p", policy, **args) == evaluate_policy("p", policy, **args)


def test_a_policy_that_stops_immediately_scores_zero_success():
    conditions, strategies = _world()
    cfg = SimulationConfig(trials=100, seed=1)
    report = evaluate_policy(
        "quit", lambda believed, failed: None, strategies, strategies, conditions, 30, cfg
    )
    assert report.success_rate == 0.0 and report.mean_seconds == 0.0 and report.mean_score == 0.0


def test_evaluate_policy_rejects_mismatched_models():
    conditions, strategies = _world()
    with pytest.raises(ValueError, match="same strategy names"):
        evaluate_policy("x", fixed_order_policy([]), strategies[:2], strategies, conditions,
                        5, SimulationConfig(trials=50))
