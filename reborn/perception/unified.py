"""Normalize hybrid observations into typed, local desktop facts."""
from datetime import datetime, timezone
from reborn.domain.world_state import (
    AccessibleElement, AccessibilityState, ActiveWindow, DesktopWorldState,
)
from .hybrid import observe_hybrid


def normalize_observation(hybrid, *, captured_at=None):
    uia = hybrid.uia
    stamp = captured_at if captured_at is not None else datetime.now(timezone.utc)
    reasons = uia.reasons + ((hybrid.reason,) if hybrid.reason and hybrid.reason not in uia.reasons else ())
    common = dict(captured_at=stamp, mode=hybrid.mode, reasons=reasons,
                  attempts=uia.attempts, elapsed=uia.elapsed, scan_counts=uia.scan_counts)
    if hybrid.mode not in {"uia", "local_screenshot"} or uia.window is None:
        return DesktopWorldState(**{**common, "mode": "unavailable"})
    window = uia.window
    snapshot = uia.snapshot
    accessibility = None
    # Keep UIA and screenshot modes distinct: a failed UIA scan is not reliable
    # structured evidence, and may predate the screenshot.
    if hybrid.mode == "uia":
        if snapshot is None or snapshot.errors or snapshot.truncated:
            return DesktopWorldState(**{**common, "mode": "unavailable",
                                        "reasons": reasons + ("invalid_uia_snapshot",)})
        elements = []
        for index, (depth, e) in enumerate(snapshot.elements):
            parent = snapshot.parents[index] if index < len(snapshot.parents) else -1
            # Repeat the existing privacy guard at the normalization boundary.
            name, value = e.name, e.value
            if e.password is not False:
                value = ""
                if e.password is True or e.control_type in {"Edit", "Document", "ComboBox"}:
                    name = ""
            elements.append(AccessibleElement(index, parent, depth, e.control_type,
                                              name, value, e.bounds, e.enabled, e.offscreen, e.password))
        accessibility = AccessibilityState(tuple(elements), snapshot.errors,
                                           snapshot.truncated, snapshot.seconds)
    elif hybrid.screenshot is None:
        return DesktopWorldState(**{**common, "mode": "unavailable",
                                    "reasons": reasons + ("missing_screenshot",)})
    return DesktopWorldState(**common,
                             active_window=ActiveWindow(window.title, window.process_name),
                             window_handle=window.handle, process_id=window.process_id,
                             accessibility=accessibility,
                             screenshot=hybrid.screenshot if hybrid.mode == "local_screenshot" else None)


class DesktopPerception:
    """Read-only local observation service; not yet wired to legacy Agent."""
    def __init__(self, reader, capture=None):
        self._reader = reader
        self._capture = capture

    def observe(self, **options):
        return normalize_observation(observe_hybrid(self._reader, self._capture, **options))
