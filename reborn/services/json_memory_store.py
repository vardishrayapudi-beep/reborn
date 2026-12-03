import json
import logging
from datetime import datetime
from pathlib import Path

from reborn.domain.memory_record import MemoryRecord

logger = logging.getLogger(__name__)

DEFAULT_MEMORY_PATH = Path.home() / ".reborn" / "memory.jsonl"


class JsonMemoryStore:
    """
    Concrete MemoryStore backed by a local JSON Lines (.jsonl) file —
    one JSON object per line, one line per MemoryRecord.

    Chosen deliberately over a database or vector store for v1: no new
    runtime dependency (uses only the standard library), trivially
    human-readable for debugging, append-only writes are simple and
    safe, and REBORN's memory volume (one record per run) will stay
    small for a long time. This is the "simplest reliable
    implementation" the project called for, not a permanent ceiling —
    MemoryStore is a Protocol specifically so this can be swapped
    later without touching Memory, GoalEvaluator, or Planner.
    """

    def __init__(self, path: Path | str = DEFAULT_MEMORY_PATH) -> None:
        self._path = Path(path)

    def append(self, record: MemoryRecord) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(self._serialize(record)) + "\n")

    def load_all(self) -> list[MemoryRecord]:
        if not self._path.exists():
            return []

        records: list[MemoryRecord] = []
        with self._path.open("r", encoding="utf-8") as f:
            for line_number, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(self._deserialize(json.loads(line)))
                except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                    logger.warning(
                        "Skipping corrupted memory record at %s line %d",
                        self._path,
                        line_number,
                    )
                    # One corrupted line should not take down every past
                    # memory. Memory is supplementary context, not a
                    # correctness-critical store — skip the bad line and
                    # keep whatever else is readable, rather than
                    # raising and losing everything.
                    continue
        return records

    @staticmethod
    def _serialize(record: MemoryRecord) -> dict:
        return {
            "goal_objective": record.goal_objective,
            "completed": record.completed,
            "reason": record.reason,
            "cycles_run": record.cycles_run,
            "actions_taken": list(record.actions_taken),
            "created_at": record.created_at.isoformat(),
        }

    @staticmethod
    def _deserialize(data: dict) -> MemoryRecord:
        return MemoryRecord(
            goal_objective=data["goal_objective"],
            completed=data["completed"],
            reason=data.get("reason"),
            cycles_run=data["cycles_run"],
            actions_taken=tuple(data.get("actions_taken", [])),
            created_at=datetime.fromisoformat(data["created_at"]),
        )
