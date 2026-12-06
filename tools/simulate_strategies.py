"""
Offline Monte Carlo experiments for REBORN's strategy selection.

No desktop, no LLM, no network: pure simulation, runnable on any OS.

    python tools/simulate_strategies.py
    python tools/simulate_strategies.py --trials 2000 --episodes 300 --seed 7

Three experiments:
  1. RANKING   Which route order does the selector prefer from priors alone?
  2. EVIDENCE  How do beliefs and the preferred route change as routes fail?
  3. ROBUSTNESS  The selector believes the default priors. Does it still beat
                 fixed hard-coded orders when the real world is different?
  4. LEARNED HISTORY  After many logged runs show that an app never launches
                 locally, does the selector now beat a fixed order?

Experiment 3 is the honest test. Scoring the selector in a world that matches
its own beliefs would only prove it is self-consistent. The conclusions are
only as good as the scenarios you feed it, so add your own below.
"""

import argparse
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reborn.domain.strategy import StrategyKind, StrategyOutcome  # noqa: E402
from reborn.domain.target import Target  # noqa: E402
from reborn.services.policy_evaluation import (  # noqa: E402
    evaluate_policy,
    fixed_order_policy,
    selector_policy,
)
from reborn.services.strategy_catalog import DEFAULT_CONDITIONS, StrategyCatalog  # noqa: E402
from reborn.services.strategy_selector import StrategySelector  # noqa: E402
from reborn.services.strategy_simulator import SimulationConfig  # noqa: E402
from reborn.services.strategy_stats import StrategyStats  # noqa: E402

# Placeholder target with every route available. Nothing here names a real app.
TARGET = Target("Demo App", web_url="https://demo.example/app", winget_id="Publisher.Package")

# Worlds that differ from the selector's beliefs (edit freely).
SCENARIOS = {
    "as believed": {},
    "flaky internet": {"internet": 0.5},
    "app rarely installed": {"installed": 0.2},
    "no install rights": {"install_rights": 0.1},
}

FIXED_ORDERS = {
    "fixed: reuse>launch>web>install": ["reuse_open", "launch_local", "web_equivalent", "install"],
    "fixed: web>launch>reuse>install": ["web_equivalent", "launch_local", "reuse_open", "install"],
    "fixed: install>web>launch>reuse": ["install", "web_equivalent", "launch_local", "reuse_open"],
}


def experiment_ranking(strategies, cfg):
    print("\n=== 1. RANKING from priors only ===")
    decision = StrategySelector(DEFAULT_CONDITIONS, cfg).choose(strategies, allow_irreversible=True)
    print(f"{'order':62} {'P(ok)':>6} {'secs':>6} {'effort':>6} {'score':>7}")
    for r in decision.ranking:
        print(f"{' > '.join(r.order):62} {r.p_success:6.0%} {r.mean_seconds:6.1f} "
              f"{r.mean_effort:6.2f} {r.score:7.1f}")
    print(f"-> first move: {decision.strategy.name}")


def experiment_evidence(strategies, cfg):
    print("\n=== 2. EVIDENCE: beliefs after routes fail (rejection sampling) ===")
    selector = StrategySelector(DEFAULT_CONDITIONS, cfg)
    steps = [
        ("nothing has failed", set()),
        ("web_equivalent failed", {"web_equivalent"}),
        ("launch_local failed", {"launch_local"}),
        ("reuse_open + launch_local failed", {"reuse_open", "launch_local"}),
    ]
    header = "".join(f"{'P(' + c + ')':>18}" for c in DEFAULT_CONDITIONS)
    print(f"{'situation':36}{header}   next move")
    for label, failed in steps:
        d = selector.choose(strategies, failed=failed, allow_irreversible=True)
        beliefs = "".join(f"{d.condition_posteriors[c]:18.2f}" for c in DEFAULT_CONDITIONS)
        move = d.strategy.name if d.strategy else "ASK THE USER"
        print(f"{label:36}{beliefs}   {move}")
    print("(a failed web route makes 'no internet' likelier, which also lowers install)")


def experiment_robustness(strategies, cfg, episodes, seed):
    print(f"\n=== 3. ROBUSTNESS: {episodes} episodes per cell, identical true worlds for every policy ===")
    print("score = 100*success - 0.05*seconds - 20*effort   (install assumed approved)\n")
    selector = StrategySelector(DEFAULT_CONDITIONS, cfg)
    policies = {"selector (adaptive)": selector_policy(selector)}
    policies.update({name: fixed_order_policy(order) for name, order in FIXED_ORDERS.items()})

    print(f"{'scenario':24}{'policy':36}{'success':>9}{'secs':>8}{'effort':>8}{'score':>8}")
    for scenario, overrides in SCENARIOS.items():
        truth_conditions = {**DEFAULT_CONDITIONS, **overrides}
        reports = [
            evaluate_policy(name, policy, strategies, strategies, truth_conditions,
                            episodes, cfg, seed=seed)
            for name, policy in policies.items()
        ]
        best = max(r.mean_score for r in reports)
        for r in reports:
            mark = "  <- best" if r.mean_score == best else ""
            print(f"{scenario:24}{r.name:36}{r.success_rate:9.0%}{r.mean_seconds:8.1f}"
                  f"{r.mean_effort:8.2f}{r.mean_score:8.1f}{mark}")
        print()
    print("How to read this: if the selector only ties the best fixed order, then for this")
    print("route set a hard-coded order is just as good. The selector's value is then its")
    print("safety rails (confirmation gate, verification, ask-the-user floor, learning),")
    print("not the ranking itself. It should clearly win only where fixed orders lose,")
    print("e.g. many routes, large per-app differences, or costly user effort.")


def experiment_learned_history(cfg, episodes, seed):
    print("\n=== 4. LEARNED HISTORY: an app that never launches locally (15 logged runs per route) ===")
    now = datetime.now(timezone.utc)
    history = (
        [StrategyOutcome(StrategyKind.LAUNCH_LOCAL, TARGET.app_name, False, 3.0, now)] * 15
        + [StrategyOutcome(StrategyKind.REUSE_OPEN, TARGET.app_name, False, 1.0, now)] * 15
        + [StrategyOutcome(StrategyKind.WEB_EQUIVALENT, TARGET.app_name, True, 9.0, now)] * 15
    )
    learned = StrategyCatalog(stats=StrategyStats(history)).build(TARGET)
    print("learned P(works | conditions hold):",
          {s.name: round(s.p_success, 2) for s in learned})
    truth_conditions = {**DEFAULT_CONDITIONS, "installed": 0.02}
    selector = StrategySelector(DEFAULT_CONDITIONS, cfg)
    policies = {"selector (adaptive)": selector_policy(selector)}
    policies.update({
        "fixed: reuse>launch>web>install": fixed_order_policy(FIXED_ORDERS["fixed: reuse>launch>web>install"]),
        "fixed: web>install>launch>reuse": fixed_order_policy(
            ["web_equivalent", "install", "launch_local", "reuse_open"]),
    })
    print(f"{'policy':36}{'success':>9}{'secs':>8}{'effort':>8}{'score':>8}")
    for name, policy in policies.items():
        r = evaluate_policy(name, policy, learned, learned, truth_conditions, episodes, cfg, seed=seed)
        print(f"{r.name:36}{r.success_rate:9.0%}{r.mean_seconds:8.1f}{r.mean_effort:8.2f}{r.mean_score:8.1f}")
    print("(differences of about 1 point are within Monte Carlo noise at this episode count)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--trials", type=int, default=1000, help="simulated worlds per decision")
    parser.add_argument("--episodes", type=int, default=150, help="episodes per policy per scenario")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    cfg = SimulationConfig(trials=args.trials, seed=args.seed)
    strategies = StrategyCatalog().build(TARGET)
    random.seed(args.seed)

    experiment_ranking(strategies, cfg)
    experiment_evidence(strategies, cfg)
    experiment_robustness(strategies, cfg, args.episodes, args.seed)
    experiment_learned_history(cfg, args.episodes, args.seed)


if __name__ == "__main__":
    main()
