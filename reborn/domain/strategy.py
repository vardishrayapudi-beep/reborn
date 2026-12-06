from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from reborn.domain.action import Action


class StrategyKind(str, Enum):
    """
    Generic ways to get a target in front of the user. These are route
    *types*; nothing here is specific to any application.
    """

    REUSE_OPEN = "reuse_open"          # focus a window that already exists
    LAUNCH_LOCAL = "launch_local"      # start the locally installed app
    WEB_EQUIVALENT = "web_equivalent"  # open the web version in a browser
    INSTALL = "install"                # install it, then launch it


@dataclass(frozen=True)
class Strategy:
    """
    One concrete route to the target, with the estimates used to compare
    it against the others.

    p_success is the probability the route works GIVEN that every
    condition in `requires` holds (e.g. "internet"). Conditions are shared
    between strategies, which is how the simulator captures correlated
    failure: if one internet-dependent route fails, the others become
    less likely to work too.

    user_effort is a unitless 0..1 cost for what the route asks of the
    human (confirming, logging in, scanning a code).

    irreversible routes change the machine (installing software) and may
    only run after an explicit human confirmation. That rule is enforced
    in code by StrategyEngine, not by the score.
    """

    name: str
    kind: StrategyKind
    actions: tuple[Action, ...]
    p_success: float
    mean_seconds: float
    user_effort: float = 0.0
    irreversible: bool = False
    requires: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Strategy name cannot be empty")
        if not self.actions:
            raise ValueError("Strategy needs at least one action")
        if not 0.0 <= self.p_success <= 1.0:
            raise ValueError("Strategy p_success must be within [0, 1]")
        if self.mean_seconds <= 0:
            raise ValueError("Strategy mean_seconds must be positive")
        if not 0.0 <= self.user_effort <= 1.0:
            raise ValueError("Strategy user_effort must be within [0, 1]")
        if any(not c.strip() for c in self.requires):
            raise ValueError("Strategy requires cannot contain empty names")


@dataclass(frozen=True)
class StrategyOutcome:
    """One observed attempt of a strategy kind on an app, kept so success
    rates and durations can be learned instead of guessed."""

    kind: StrategyKind
    app_name: str
    succeeded: bool
    seconds: float
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.app_name.strip():
            raise ValueError("StrategyOutcome app_name cannot be empty")
        if self.seconds < 0:
            raise ValueError("StrategyOutcome seconds cannot be negative")
