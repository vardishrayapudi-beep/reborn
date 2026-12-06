from datetime import datetime, timezone
from reborn.domain.world_state import Screenshot, WorldState, DesktopWorldState
from reborn.perception.adaptive import Observation
from reborn.perception.hybrid import HybridObservation
from reborn.perception.unified import normalize_observation, DesktopPerception
from reborn.perception.uia_tree import Element, Snapshot, Window

WINDOW = Window("Private title", "Example", "example.exe", 10, 20)
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


def observation(status="uia_candidate"):
    snap = Snapshot(((0, Element("Window", "Private title")),
                     (1, Element("Edit", "secret password", "secret", password=True)),
                     (1, Element("Text", "hello", offscreen=False))),
                    0, False, 0.1, (-1, 0, 0))
    return Observation(WINDOW, snap, status, (), 1, 0.1, (3,))


def test_uia_state():
    state = normalize_observation(HybridObservation(observation(), mode="uia"), captured_at=STAMP)
    assert isinstance(state, DesktopWorldState)
    assert state.captured_at == STAMP and state.window_handle == 10 and state.process_id == 20
    assert state.screenshot is None and state.accessibility.elements[2].parent == 0
    assert state.accessibility.elements[2].name == "hello"


def test_password_and_repr():
    state = normalize_observation(HybridObservation(observation(), mode="uia"))
    e = state.accessibility.elements[1]
    assert e.name == e.value == ""
    assert "Private title" not in repr(state) and "hello" not in repr(state)


def test_screenshot_state():
    image = Screenshot(b"test", 1, 1)
    state = normalize_observation(HybridObservation(observation("fallback_recommended"), image, "local_screenshot"))
    assert state.screenshot is image and state.accessibility is None


def test_unavailable_discards_data():
    state = normalize_observation(HybridObservation(observation("unstable"), reason="foreground_changed"))
    assert state.mode == "unavailable" and state.active_window is None
    assert state.accessibility is None and state.screenshot is None
    assert "foreground_changed" in state.reasons


def test_legacy_contract():
    image = Screenshot(b"test", 1, 1)
    assert WorldState(STAMP, image).screenshot is image


def test_service_no_capture_when_uia_sufficient():
    class Reader:
        def foreground_window(self):
            return WINDOW
        def root(self, window):
            return 0
        def children(self, node):
            return [1] if node == 0 else []
        def describe(self, node):
            return Element("Text", "hello", offscreen=False) if node else Element("Window")
    def capture():
        raise AssertionError("unexpected capture")
    state = DesktopPerception(Reader(), capture).observe(phrases=("hello",))
    assert state.mode == "uia" and state.screenshot is None


def test_invalid_modalities():
    assert normalize_observation(HybridObservation(observation(), mode="local_screenshot")).mode == "unavailable"
    missing = Observation(WINDOW, None, "uia_candidate", (), 1, 0.1)
    assert normalize_observation(HybridObservation(missing, mode="uia")).mode == "unavailable"
