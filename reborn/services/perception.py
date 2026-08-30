from datetime import datetime, timezone
import io

import mss
import psutil
from PIL import Image

from reborn.domain.world_state import ActiveWindow, Screenshot, UIElementState, WorldState
from reborn.services.ui_automation import UIAutomationError, UIAutomationService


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

    Structured UI state (`ui_elements`) is now the primary source of
    desktop understanding, obtained via an injected
    UIAutomationService — dramatically cheaper than a screenshot
    interpreted by a VLM on every cycle. Screenshot capture remains
    available and is still attempted by default, for fallback
    perception, debugging, and future VLM use — but a screenshot
    capture failure no longer prevents producing a valid WorldState,
    since `screenshot` is now optional (see world_state.py). A UI
    Automation failure is likewise never fatal to observe(): it
    degrades to an empty `ui_elements` tuple, representing "no
    structured state observed" — never fabricated.
    """

    def __init__(self, ui_automation: UIAutomationService | None = None) -> None:
        self._ui_automation = ui_automation or UIAutomationService()

    def observe(self) -> WorldState:
        active_window = self._get_active_window()
        return WorldState(
            captured_at=datetime.now(timezone.utc),
            active_window=active_window,
            ui_elements=self._observe_ui_elements(active_window),
            screenshot=self._try_capture_screen(),
        )

    def _try_capture_screen(self) -> Screenshot | None:
        """
        Attempts a full virtual-screen (all monitors) PNG capture.

        Unlike the earlier screenshot-required design, a capture
        failure here degrades to None rather than propagating:
        screenshot is now a fallback/debugging aid, not the primary —
        or only — source of desktop understanding, so its absence is
        a legitimate observable state, not a Perception failure.
        _capture_screen() itself still raises RuntimeError on failure
        (unchanged, existing contract) — this wrapper is the only new
        thing, and it is where that failure now gets absorbed rather
        than propagated all the way out of observe().
        """
        try:
            return self._capture_screen()
        except RuntimeError:
            return None

    def _capture_screen(self) -> Screenshot:
        """
        Captures the full virtual screen (all monitors) as a PNG.

        Raises RuntimeError on failure. This method's contract is
        unchanged from before screenshot became optional on
        WorldState — observe() itself no longer requires this to
        succeed (see _try_capture_screen), but _capture_screen() is
        still available to be called directly wanting a hard failure
        signal, e.g. for a future explicit "capture a screenshot now"
        action.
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

        A missing active window is a legitimate observable state —
        not a Perception failure — so this fails soft rather than
        raising.

        win32gui/win32process (pywin32) are imported lazily, inside
        this method, rather than at module scope. They are Windows-
        only and not installable elsewhere; a module-level import
        would make this entire module — and every ordinary unit test
        that merely imports it — fail on any non-Windows machine,
        which is exactly the cross-platform importability problem
        UIAutomationService's lazy pywinauto import already avoids.
        This is a pure import-location change: behavior on Windows is
        identical to before.
        """
        try:
            import win32gui
            import win32process

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None

            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            process_name = psutil.Process(pid).name()

            return ActiveWindow(title=title, process_name=process_name)
        except Exception:
            return None

    def _observe_ui_elements(self, active_window: ActiveWindow | None) -> tuple[UIElementState, ...]:
        """
        Returns a structured snapshot of the active window's UI
        elements, translated from service-layer ElementInfo into
        domain-level UIElementState (see world_state.py for why that
        translation exists rather than importing ElementInfo
        directly).

        Degrades to an empty tuple — never raises — whenever
        structured state genuinely isn't available: no active window,
        an empty/untitled window title, or any UIAutomationError while
        resolving the window or enumerating it. This mirrors the
        existing fail-soft convention for active-window detection
        above; an empty tuple honestly represents "nothing observed",
        which is different from fabricating placeholder elements.
        """
        if active_window is None or not active_window.title.strip():
            return ()

        try:
            window = self._ui_automation.find_window(active_window.title)
            elements = self._ui_automation.enumerate_elements(window)
        except UIAutomationError:
            return ()

        return tuple(
            UIElementState(
                name=element.name,
                control_type=element.control_type,
                automation_id=element.automation_id,
                class_name=element.class_name,
            )
            for element in elements
        )
