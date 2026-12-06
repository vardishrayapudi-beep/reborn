from dataclasses import replace
from datetime import datetime, timezone
import pytest
from reborn.domain.world_state import (
    AccessibleElement, AccessibilityState, ActiveWindow, DesktopWorldState, Screenshot,
)
from reborn.perception.changes import compare, monitor

NOW = datetime.now(timezone.utc)
NODE = AccessibleElement(0, -1, 0, "Text", "private text", "", (0, 0, 1, 1))


def state(nodes=(NODE,)):
    return DesktopWorldState(NOW, "uia", ActiveWindow("private title", "app.exe"),
                             10, 20, AccessibilityState(nodes, 0, False, 0.1))


def test_initial_and_unchanged():
    s = state()
    assert compare(None, s).kind == "initial"
    assert compare(s, replace(s, attempts=3, elapsed=2)).kind == "unchanged"


def test_text_and_bounds_change():
    s = state()
    t = state((replace(NODE, name="new private text", bounds=(1, 1, 2, 2)),))
    event = compare(s, t)
    assert event.kind == "uia_changed" and event.added == event.removed == 1
    assert "private" not in repr(event)


def test_duplicates_and_structure():
    s = state()
    t = state((NODE, replace(NODE, index=1, parent=0, depth=1)))
    event = compare(s, t)
    assert event.added == 1 and event.removed == 0 and event.structure_changed
    assert compare(t, s).removed == 1


def test_window_and_title():
    s = state()
    assert compare(s, replace(s, window_handle=11)).kind == "window_changed"
    assert compare(s, replace(s, process_id=21)).kind == "window_changed"
    event = compare(s, replace(s, active_window=ActiveWindow("new", "app.exe")))
    assert event.kind == "uia_changed" and event.title_changed


def test_visual_and_modality():
    s = state()
    v = replace(s, mode="local_screenshot", accessibility=None, screenshot=Screenshot(b"a", 1, 1))
    assert compare(s, v).kind == "modality_changed"
    assert compare(v, v).kind == "unchanged"
    assert compare(v, replace(v, screenshot=Screenshot(b"b", 1, 1))).kind == "visual_changed"


def test_unavailable_and_recovery():
    s = state()
    bad = DesktopWorldState(NOW, "unavailable")
    assert compare(s, bad).kind == "unavailable"
    assert compare(bad, s).kind == "recovered"
    assert compare(s, replace(s, accessibility=replace(s.accessibility, truncated=True))).kind == "unavailable"


def test_monitor_fresh_samples():
    s = state()
    values = iter((s, s, DesktopWorldState(NOW, "unavailable"), s))
    pauses = []
    events = list(monitor(lambda: next(values), samples=4, pause=pauses.append))
    assert [e.kind for e in events] == ["initial", "unchanged", "unavailable", "recovered"]
    assert pauses == [1, 1, 1]


def test_limits():
    with pytest.raises(ValueError):
        list(monitor(state, samples=0))
    with pytest.raises(ValueError):
        list(monitor(state, interval=float("nan")))
