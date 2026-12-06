"""Local comparison of fresh desktop observations.

UIA nodes lack stable runtime IDs: compare multisets, not guessed identities.
Never emit raw text, image bytes or fingerprints in change events.
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from time import sleep
from typing import Callable, Iterator
from reborn.domain.world_state import DesktopWorldState


@dataclass(frozen=True)
class ChangeEvent:
    kind: str
    added: int = 0
    removed: int = 0
    structure_changed: bool = False
    title_changed: bool = False


def _identity(state):
    return (state.window_handle, state.process_id,
            state.active_window.process_name if state.active_window else None)


def _valid(state):
    return (state.active_window is not None and state.window_handle is not None
            and ((state.mode == "uia" and state.accessibility is not None
                  and not state.accessibility.errors and not state.accessibility.truncated)
                 or (state.mode == "local_screenshot" and state.screenshot is not None)))


def _node_key(e):
    return (e.control_type, e.name, e.value, e.bounds, e.enabled, e.offscreen, e.password)


def compare(previous: DesktopWorldState | None, current: DesktopWorldState) -> ChangeEvent:
    if not _valid(current):
        return ChangeEvent("unavailable")
    if previous is None:
        return ChangeEvent("initial")
    if not _valid(previous):
        return ChangeEvent("recovered")
    if _identity(previous) != _identity(current):
        return ChangeEvent("window_changed")
    title_changed = previous.active_window.title != current.active_window.title
    if previous.mode != current.mode:
        return ChangeEvent("modality_changed", title_changed=title_changed)
    if current.mode == "uia":
        old = previous.accessibility.elements
        new = current.accessibility.elements
        before = Counter(_node_key(e) for e in old)
        after = Counter(_node_key(e) for e in new)
        added = sum((after - before).values())
        removed = sum((before - after).values())
        # Ordered hierarchy captures moves/reordering even with equal multisets.
        structure = tuple((e.parent, e.depth, e.control_type) for e in old) != tuple(
            (e.parent, e.depth, e.control_type) for e in new)
        order_changed = tuple(_node_key(e) for e in old) != tuple(_node_key(e) for e in new)
        changed = bool(added or removed or structure or order_changed or title_changed)
        return ChangeEvent("uia_changed" if changed else "unchanged", added, removed,
                           structure, title_changed)
    a, b = previous.screenshot, current.screenshot
    changed = ((a.width, a.height, a.format) != (b.width, b.height, b.format)
               or sha256(a.image_bytes).digest() != sha256(b.image_bytes).digest())
    return ChangeEvent("visual_changed" if changed or title_changed else "unchanged",
                       title_changed=title_changed)


def monitor(observe: Callable[[], DesktopWorldState], *, samples: int = 10,
            interval: float = 1.0, pause: Callable[[float], None] = sleep
            ) -> Iterator[ChangeEvent]:
    """Bounded synchronous polling; retain only the preceding state in memory.

    Always acquire fresh observations; unchanged only suppresses downstream
    processing. No claim of event completeness between polls.
    """
    if not 1 <= samples <= 1000 or not isfinite(interval) or interval < 0.25:
        raise ValueError("Invalid monitoring limits")
    previous = None
    for i in range(samples):
        current = observe()
        event = compare(previous, current)
        previous = current if _valid(current) else DesktopWorldState(
            current.captured_at, "unavailable")
        yield event
        if i + 1 < samples:
            pause(interval)
