import json
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

from reborn.domain.strategy import StrategyKind, StrategyOutcome

logger = logging.getLogger(__name__)

DEFAULT_OUTCOME_PATH = Path.home() / ".reborn" / "strategy_outcomes.jsonl"


class StrategyOutcomeStore:
    """
    Append-only JSON Lines log of StrategyOutcomes, same approach and same
    reasons as JsonMemoryStore: stdlib only, human-readable, and a corrupt
    line is skipped instead of losing every other record.

    Kept separate from Memory on purpose. Memory feeds text to the model;
    these are numbers that feed the simulator. Mixing them would let
    Memory become a second reasoning engine.
    """

    def __init__(self, path: Path | str = DEFAULT_OUTCOME_PATH) -> None:
        self._path = Path(path)

    def append(self, outcome: StrategyOutcome) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(self._serialize(outcome)) + "\n")

    def load_all(self) -> list[StrategyOutcome]:
        if not self._path.exists():
            return []
        outcomes: list[StrategyOutcome] = []
        with self._path.open("r", encoding="utf-8") as f:
            for line_number, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    outcomes.append(self._deserialize(json.loads(line)))
                except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                    logger.warning(
                        "Skipping corrupted strategy outcome at %s line %d", self._path, line_number
                    )
                    continue
        return outcomes

    @staticmethod
    def _serialize(o: StrategyOutcome) -> dict:
        return {
            "kind": o.kind.value,
            "app_name": o.app_name,
            "succeeded": o.succeeded,
            "seconds": o.seconds,
            "created_at": o.created_at.isoformat(),
        }

    @staticmethod
    def _deserialize(d: dict) -> StrategyOutcome:
        return StrategyOutcome(
            kind=StrategyKind(d["kind"]),
            app_name=d["app_name"],
            succeeded=bool(d["succeeded"]),
            seconds=float(d["seconds"]),
            created_at=datetime.fromisoformat(d["created_at"]),
        )


class StrategyStats:
    """
    Turns logged outcomes into estimates by shrinking towards a prior.

    Two levels: an app-specific estimate is pulled towards the estimate
    for that strategy kind across all apps, which is itself pulled towards
    the hand-set prior. `prior_strength` is the number of pseudo-attempts
    the prior is worth: with 4, one observed success moves a 0.5 prior to
    0.6, while twenty observations mostly override it. So a single unlucky
    failure cannot permanently ban a route.

    These are MARGINAL rates (they include the days the internet was
    down). StrategyCatalog converts them back to the conditional rates the
    simulator expects.
    """

    def __init__(self, outcomes: Iterable[StrategyOutcome] = (), prior_strength: float = 4.0) -> None:
        if prior_strength <= 0:
            raise ValueError("prior_strength must be positive")
        self._k = prior_strength
        # (attempts, successes, total seconds)
        self._by_kind: dict[StrategyKind, list[float]] = defaultdict(lambda: [0, 0, 0.0])
        self._by_target: dict[tuple[StrategyKind, str], list[float]] = defaultdict(lambda: [0, 0, 0.0])
        for o in outcomes:
            for bucket in (self._by_kind[o.kind], self._by_target[(o.kind, o.app_name.lower())]):
                bucket[0] += 1
                bucket[1] += 1 if o.succeeded else 0
                bucket[2] += o.seconds

    def estimate(
        self, kind: StrategyKind, app_name: str, prior_p: float, prior_seconds: float
    ) -> tuple[float, float]:
        """Returns (marginal success probability, mean seconds)."""
        k = self._k
        n, wins, secs = self._by_kind.get(kind, (0, 0, 0.0))
        kind_p = (wins + k * prior_p) / (n + k)
        kind_s = (secs + k * prior_seconds) / (n + k)

        tn, twins, tsecs = self._by_target.get((kind, app_name.lower()), (0, 0, 0.0))
        p = (twins + k * kind_p) / (tn + k)
        s = (tsecs + k * kind_s) / (tn + k)
        return p, s
