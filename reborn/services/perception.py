from datetime import datetime, timezone
import io

import mss
import psutil
import win32gui
import win32process
from PIL import Image

from reborn.domain.world_state import ActiveWindow, Screenshot, WorldState


class Perception:
    """
    Observes the current desktop and normalizes what it finds into
    a WorldState.

    Responsible only for observation. Never plans, never executes,
    never interprets or guesses at meaning. Always produces a fresh
    WorldState; never reuses or merges with a prior one.

    Windows-specific implementation. Capture logic is isolated in
    private methods so a future cross-platform abstraction, if one
    becomes a real requirement, can be extracted without reworking
    the public observe() contract.
    """

    def observe(self) -> WorldState:
        screenshot = self._capture_screen()
        active_window = self._get_active_window()
        return WorldState(
            captured_at=datetime.now(timezone.utc),
            screenshot=screenshot,
            active_window=active_window,
        )

    def _capture_screen(self) -> Screenshot:
        """
        Captures the full virtual screen (all monitors) as a PNG.

        Raises RuntimeError on failure. Screenshot is a required
        field on WorldState, so a capture failure can never produce
        a valid WorldState — it must surface loudly, not degrade
        into an incomplete result.
        """
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[0]  # full virtual screen, all displays
                raw = sct.grab(monitor)
                image = Image.frombytes("RGB", raw.size, raw.rgb)
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                return Screenshot(
                    image_bytes=buffer.getvalue(),
                    width=raw.width,
                    height=raw.height,
                    format="png",
                )
        except Exception as exc:
            raise RuntimeError("Failed to capture screen") from exc

    def _get_active_window(self) -> ActiveWindow | None:
        """
        Returns metadata about the currently focused window, or None
        if no window is focused or its details can't be determined.

        Unlike screen capture, a missing active window is a
        legitimate observable state — not a Perception failure —
        so this fails soft rather than raising.
        """
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None

            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            process_name = psutil.Process(pid).name()

            return ActiveWindow(title=title, process_name=process_name)
        except Exception:
            return None
