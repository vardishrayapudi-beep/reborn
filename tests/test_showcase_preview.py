from datetime import datetime, timezone
from reborn.domain.world_state import DesktopWorldState, AccessibilityState, AccessibleElement
from reborn.perception.preview import evidence, local_preview, reasoning_preview


def state():
    rows = (
        AccessibleElement(0, -1, 0, "Window", "private title", "", offscreen=False),
        AccessibleElement(1, 0, 1, "Button", "Share", "", offscreen=False),
        AccessibleElement(2, 0, 1, "Edit", "secret", "secret", offscreen=False),
        AccessibleElement(3, 0, 1, "Text", "hidden", "", offscreen=True),
    )
    return DesktopWorldState(datetime.now(timezone.utc), "uia",
                             accessibility=AccessibilityState(rows, 0, False, 0.1))


def test_evidence_filters():
    assert evidence(state()) == [{"type": "Button", "label": "Share"}]


def test_local_preview():
    assert "1/1" in local_preview(state(), ("Share",)).summary


def test_cloud_opt_in():
    assert reasoning_preview("goal", state(), None).status == "blocked"


def test_cloud_text_only():
    class Client:
        def complete(self, prompt, image_bytes=None):
            assert image_bytes is None and "Share" in prompt and "secret" not in prompt
            return '{"summary":"Observed button","next_step":"Inspect button"}'
    assert reasoning_preview("goal", state(), Client(), allow_cloud=True).status == "suggested"


def test_invalid_response():
    class Client:
        def complete(self, *a, **kw):
            return "not json"
    assert reasoning_preview("goal", state(), Client(), allow_cloud=True).status == "reasoning_failed"


def test_unavailable():
    s = DesktopWorldState(datetime.now(timezone.utc), "unavailable")
    assert reasoning_preview("goal", s, None, allow_cloud=True).status == "unavailable"
