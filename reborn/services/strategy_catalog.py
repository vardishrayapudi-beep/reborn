import math
from dataclasses import dataclass
from typing import Callable, Mapping

from reborn.domain.action import (
    FocusWindowAction,
    InstallAppAction,
    OpenAppAction,
    OpenUrlAction,
    WaitAction,
)
from reborn.domain.strategy import Strategy, StrategyKind
from reborn.domain.target import Target
from reborn.services.strategy_stats import StrategyStats


@dataclass(frozen=True)
class StrategyPrior:
    """Starting belief about a route kind, before any history exists.
    p_success is conditional on `requires` holding. These numbers are
    guesses; StrategyStats replaces them as outcomes accumulate."""

    p_success: float
    mean_seconds: float
    user_effort: float
    irreversible: bool
    requires: frozenset[str]


# Shared conditions and the prior probability each one holds. They are what
# makes failures correlated in the simulator. Tune them for your machine.
DEFAULT_CONDITIONS: dict[str, float] = {
    "internet": 0.97,        # web and install routes need it
    "installed": 0.80,       # reuse and local launch need the app on this machine
    "install_rights": 0.85,  # winget install can actually succeed here
}

DEFAULT_PRIORS: dict[StrategyKind, StrategyPrior] = {
    StrategyKind.REUSE_OPEN: StrategyPrior(0.45, 1.5, 0.0, False, frozenset({"installed"})),
    StrategyKind.LAUNCH_LOCAL: StrategyPrior(0.92, 4.0, 0.0, False, frozenset({"installed"})),
    StrategyKind.WEB_EQUIVALENT: StrategyPrior(0.85, 10.0, 0.3, False, frozenset({"internet"})),
    StrategyKind.INSTALL: StrategyPrior(
        0.85, 90.0, 0.6, True, frozenset({"internet", "install_rights"})
    ),
}


class StrategyCatalog:
    """
    Builds the concrete strategies available for one Target.

    Route availability follows the Target: no web_url means no web route,
    no winget_id means no install route. Estimates come from the priors,
    replaced by learned values when StrategyStats has history.

    If `can_launch` is given (Executor.can_launch), apps it refuses get no
    launch route and no install route: a launch that is certain to be refused
    would only pollute the learned statistics, and an install that cannot be
    followed by a launch would change the machine for nothing.
    """

    def __init__(
        self,
        conditions: Mapping[str, float] = DEFAULT_CONDITIONS,
        priors: Mapping[StrategyKind, StrategyPrior] = DEFAULT_PRIORS,
        stats: StrategyStats | None = None,
        can_launch: Callable[[str], bool] | None = None,
    ) -> None:
        self._conditions = dict(conditions)
        self._priors = dict(priors)
        self._stats = stats
        self._can_launch = can_launch

    @property
    def conditions(self) -> dict[str, float]:
        return dict(self._conditions)

    def build(self, target: Target) -> list[Strategy]:
        launchable = self._can_launch is None or self._can_launch(target.app_name)
        strategies = [
            self._make(StrategyKind.REUSE_OPEN, target,
                       (FocusWindowAction(target.window_term), WaitAction(0.5))),
        ]
        if launchable:
            strategies.append(self._make(StrategyKind.LAUNCH_LOCAL, target,
                                         (OpenAppAction(target.app_name),)))
        if target.web_url:
            strategies.append(self._make(
                StrategyKind.WEB_EQUIVALENT, target,
                (OpenUrlAction(target.web_url), WaitAction(4.0)),
            ))
        if target.winget_id and launchable:
            strategies.append(self._make(
                StrategyKind.INSTALL, target,
                (InstallAppAction(target.winget_id), OpenAppAction(target.app_name)),
            ))
        return strategies

    def _make(self, kind: StrategyKind, target: Target, actions: tuple) -> Strategy:
        prior = self._priors[kind]
        p_conditional, seconds = prior.p_success, prior.mean_seconds

        if self._stats is not None:
            # Learned rates are marginal (they include condition failures), but the
            # simulator wants p given the conditions hold. Convert both ways so the
            # condition probabilities are not counted twice.
            p_requires = math.prod(self._conditions[c] for c in prior.requires)
            marginal, seconds = self._stats.estimate(
                kind, target.app_name, prior.p_success * p_requires, prior.mean_seconds
            )
            p_conditional = min(0.98, max(0.02, marginal / p_requires)) if p_requires > 0 else 0.02

        return Strategy(
            name=kind.value,
            kind=kind,
            actions=actions,
            p_success=p_conditional,
            mean_seconds=max(seconds, 0.1),
            user_effort=prior.user_effort,
            irreversible=prior.irreversible,
            requires=prior.requires,
        )
