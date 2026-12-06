"""Read-only, goal-sensitive UIA assessment. No model calls or input actions."""
from dataclasses import dataclass, field, replace
from math import isfinite
from time import monotonic, sleep
from typing import Callable, Protocol

from .probe_analysis import normalize, summarize, CONTENT_TYPES
from .uia_tree import Snapshot, TreeReader, Window, WalkLimits, walk


class ForegroundReader(TreeReader, Protocol):
    def foreground_window(self) -> Window | None: ...


@dataclass(frozen=True)
class Observation:
    window: Window | None = field(repr=False)
    snapshot: Snapshot | None = field(repr=False)
    status: str
    reasons: tuple[str, ...]
    attempts: int
    elapsed: float
    scan_counts: tuple[int, ...] = ()


def content_matches(snapshot: Snapshot, phrases: tuple[str, ...]) -> tuple[bool, ...]:
    """Ignore window titles, tab captions, and offscreen nodes as content evidence."""
    fields = []
    for depth, element in snapshot.elements:
        if depth == 0 or element.offscreen is not False:
            continue
        if element.control_type not in CONTENT_TYPES or element.control_type in {"TabItem", "Document"}:
            continue
        fields.extend((normalize(element.name), normalize(element.value)))
    return tuple(any(normalize(p) in value for value in fields) for p in phrases)


def assess(window: Window, snapshot: Snapshot, phrases: tuple[str, ...]) -> tuple[str, ...]:
    reasons = []
    summary = summarize(snapshot)
    if snapshot.errors or snapshot.truncated:
        reasons.append("incomplete_tree")
    if window.class_name.startswith("Chrome_WidgetWin") and not summary["document_count"]:
        reasons.append("document_missing")
    if not any(depth > 0 and e.control_type in CONTENT_TYPES - {"Document", "TabItem"}
               and e.offscreen is False and (e.name.strip() or e.value.strip())
               for depth, e in snapshot.elements):
        reasons.append("content_missing")
    if not all(content_matches(snapshot, phrases)):
        reasons.append("expected_content_missing")
    return tuple(reasons)


def same_identity(a: Window, b: Window | None) -> bool:
    return b is not None and (a.handle, a.process_name, a.process_id) == (b.handle, b.process_name, b.process_id)


def observe_foreground(reader: ForegroundReader, *, phrases: tuple[str, ...] = (),
                       limits: WalkLimits = WalkLimits(), budget: float = 6.0,
                       max_attempts: int = 3, retry_delay: float = 0.7,
                       clock: Callable[[], float] = monotonic,
                       pause: Callable[[float], None] = sleep) -> Observation:
    """Reobserve the same foreground window, with a cooperative total deadline.

    Never merges data from different windows. Insufficient UIA is a recommendation
    for visual fallback, not proof that a screenshot would solve the problem.
    """
    if not isfinite(budget) or budget <= 0 or max_attempts < 1 or not isfinite(retry_delay) or retry_delay < 0:
        raise ValueError("Invalid adaptive scan settings")
    phrases = tuple(p for p in phrases if p.strip())
    start = clock()
    window = reader.foreground_window()
    if window is None:
        return Observation(None, None, "unavailable", ("no_foreground_window",), 0, clock()-start)
    latest = None
    reasons = ("budget_exhausted",)
    attempts = 0
    counts = []
    while attempts < max_attempts:
        remaining = budget - (clock()-start)
        if remaining <= 0:
            break
        attempts += 1
        try:
            latest = walk(reader, window, replace(limits, time_budget=min(remaining, limits.time_budget)))
            reasons = assess(window, latest, phrases)
        except Exception:
            latest = None
            reasons = ("uia_read_failed",)
        counts.append(len(latest.elements) if latest is not None else 0)
        current = reader.foreground_window()
        if not same_identity(window, current):
            return Observation(None, None, "unstable", ("foreground_changed",), attempts, clock()-start, tuple(counts))
        if current.title != window.title:
            # A tab/navigation change may have occurred. Never accept the old tree.
            window = current
            latest = None
            reasons = ("title_changed_rescan",)
            continue
        if clock()-start >= budget:
            reasons = reasons + ("budget_exhausted",)
            break
        if not reasons:
            return Observation(window, latest, "uia_candidate", (), attempts, clock()-start, tuple(counts))
        if attempts < max_attempts:
            pause(min(retry_delay, max(0, budget-(clock()-start))))
    return Observation(window, latest, "fallback_recommended", reasons, attempts, clock()-start, tuple(counts))
