"""Experimental local-only hybrid observation; no execution or API calls."""
from dataclasses import dataclass, field
from typing import Callable
from reborn.domain.world_state import Screenshot
from .adaptive import Observation, observe_foreground, same_identity


@dataclass(frozen=True)
class HybridObservation:
    uia: Observation = field(repr=False)
    screenshot: Screenshot | None = field(default=None, repr=False)
    mode: str = "unavailable"
    reason: str = ""


def observe_hybrid(reader, capture: Callable[[], Screenshot] | None = None, **options):
    uia = observe_foreground(reader, **options)
    if uia.status == "uia_candidate":
        return HybridObservation(uia, mode="uia")
    if uia.status != "fallback_recommended" or uia.window is None:
        return HybridObservation(uia, reason=uia.status)
    if capture is None:
        return HybridObservation(uia, reason="capture_not_enabled")
    before = reader.foreground_window()
    if not same_identity(uia.window, before) or before.title != uia.window.title:
        return HybridObservation(uia, reason="foreground_changed_before_capture")
    try:
        image = capture()
    except Exception:
        return HybridObservation(uia, reason="capture_failed")
    after = reader.foreground_window()
    if not same_identity(before, after) or after.title != before.title:
        return HybridObservation(uia, reason="foreground_changed_after_capture")
    return HybridObservation(uia, image, "local_screenshot")


def capture_local():
    """Full virtual screen; memory only. May contain private information."""
    import io
    import mss
    from PIL import Image
    with mss.mss() as sct:
        raw = sct.grab(sct.monitors[0])
        image = Image.frombytes("RGB", raw.size, raw.rgb)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return Screenshot(buffer.getvalue(), raw.width, raw.height,
                          origin_x=sct.monitors[0]['left'], origin_y=sct.monitors[0]['top'])
