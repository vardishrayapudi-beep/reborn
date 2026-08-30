from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


class UIAutomationError(Exception):
    """
    Raised when a UI Automation operation cannot be completed.

    Same boundary convention as ExecutionError/PlanningError/
    GoalEvaluationError elsewhere in the codebase: this represents a
    mechanical failure of the operation itself, not a judgment about
    whether that failure matters to the goal. Handling it (retry,
    abort, report) belongs to whatever calls this service, not to the
    service itself.
    """


class WindowNotFoundError(UIAutomationError):
    """Raised when find_window() cannot locate any matching window."""


class ElementNotFoundError(UIAutomationError):
    """Raised when find_element() cannot locate any matching element."""


class AmbiguousElementError(UIAutomationError):
    """
    Raised by find_unique_element() when more than one descendant
    matches a query that was expected to identify exactly one
    element.

    Distinct from ElementNotFoundError: this is "found too many", not
    "found none". Kept as its own type rather than reusing
    ElementNotFoundError so callers that need to distinguish "the
    element doesn't exist" from "the name is ambiguous, refine it"
    can do so without string-matching an exception message.
    """


@dataclass(frozen=True)
class ElementQuery:
    """
    Structured criteria for locating a UI element.

    Every field is optional, but at least one must be set — an empty
    query would match every descendant of a window, which is never a
    meaningful search and almost always a caller bug. Fields present
    are combined with AND semantics: an element must match every
    criterion given, not just one.

    This is intentionally a plain data holder, not a single
    "find by visible text" shortcut — `name` alone is exactly the
    "element.window_text() == target" pattern this service is
    required to avoid depending on exclusively. Combining `name` with
    `control_type` and/or `automation_id` disambiguates elements that
    share the same visible text (e.g. two "OK" buttons in different
    dialogs).

    Deliberately does not yet include parent/ancestor or
    process-level criteria: `find_element`/`enumerate_elements`
    already scope a search to a specific window, which covers the
    "process/window" matching dimension for this phase. Ancestor-path
    matching (e.g. "inside this toolbar, inside this pane") is a real
    future need once REBORN encounters elements that only
    name/control_type/automation_id/class_name can't disambiguate,
    but nothing here forecloses adding it as another optional field
    later — it is intentionally not built ahead of a concrete case.
    """

    name: str | None = None
    control_type: str | None = None
    automation_id: str | None = None
    class_name: str | None = None

    def __post_init__(self) -> None:
        if not any((self.name, self.control_type, self.automation_id, self.class_name)):
            raise ValueError("ElementQuery requires at least one matching criterion")


@dataclass(frozen=True)
class ElementInfo:
    """
    Read-only snapshot of a resolved window/element's identifying
    properties.

    Exists so callers (and tests) can inspect what was found — log
    it, assert on it, display it for debugging — without holding a
    live pywinauto handle or needing pywinauto installed at all.
    Deliberately carries no methods and no reference back to the
    underlying control; `invoke`/`focus_element`/`type_into` operate
    on the opaque handle returned by find_window/find_element, not on
    this snapshot.
    """

    name: str
    control_type: str
    automation_id: str
    class_name: str


class UIAutomationService:
    """
    Encapsulates all pywinauto usage behind operations the rest of
    REBORN can call without knowing pywinauto exists.

    No caller of this service should ever need to import pywinauto,
    inspect a pywinauto control_type string beyond what ElementInfo
    exposes, or know that the UIA backend is in use rather than some
    other automation mechanism. That boundary is the entire purpose
    of this class — if a future perception/executor integration ever
    needs `import pywinauto`, that is this service leaking, not a
    normal extension of it.

    pywinauto itself is imported lazily, inside the default desktop
    factory, rather than at module scope. Two independent reasons:

    1. pywinauto's UIA backend depends on `comtypes`, which is
       Windows-only and not installable elsewhere. A module-level
       `from pywinauto import Desktop` would make this file fail to
       even *import* on any non-Windows machine — the same class of
       problem reborn/services/perception.py and executor.py already
       have with win32gui/pyautogui, which this phase was explicitly
       scoped not to touch. A lazy import avoids introducing a third
       instance of that problem in new code.
    2. Accepting an injected `desktop_factory` means tests exercise
       the service's real matching/dispatch logic against plain fake
       objects — no pywinauto installation, no Windows, no real
       desktop session required. Windows-only integration tests
       (living separately, see tests/services/test_ui_automation.py)
       are what actually exercise the default factory against a real
       Desktop.
    """

    def __init__(
        self,
        desktop_factory: Callable[[], Any] | None = None,
        foreground_hwnd_provider: Callable[[], int | None] | None = None,
    ) -> None:
        self._desktop_factory = desktop_factory or self._default_desktop_factory
        self._foreground_hwnd_provider = (
            foreground_hwnd_provider or self._default_foreground_hwnd_provider
        )
        self._desktop: Any | None = None

    @staticmethod
    def _default_desktop_factory() -> Any:
        from pywinauto import Desktop  # noqa: PLC0415 — see class docstring

        return Desktop(backend="uia")

    @staticmethod
    def _default_foreground_hwnd_provider() -> int | None:
        # win32gui is Windows-only (pywin32) and, like pywinauto, is
        # imported lazily here rather than at module scope, for the
        # same reason: it must not break importing this module on a
        # non-Windows machine. This mirrors the exact technique
        # Perception._get_active_window already uses successfully.
        import win32gui  # noqa: PLC0415 — see class docstring

        hwnd = win32gui.GetForegroundWindow()
        return hwnd or None

    def _desktop_instance(self) -> Any:
        if self._desktop is None:
            try:
                self._desktop = self._desktop_factory()
            except Exception as exc:
                raise UIAutomationError("Failed to initialize UI Automation desktop") from exc
        return self._desktop

    # ------------------------------------------------------------------
    # Windows
    # ------------------------------------------------------------------

    def find_window(self, title_contains: str) -> Any:
        """
        Returns the first top-level window whose title contains
        `title_contains` (case-insensitive substring match).

        Raises WindowNotFoundError if none match. A window handle
        returned here is opaque — pass it to focus_window,
        enumerate_elements, or find_element; do not inspect it
        directly.
        """
        if not title_contains.strip():
            raise ValueError("title_contains cannot be empty")

        needle = title_contains.casefold()
        try:
            windows = self._desktop_instance().windows()
        except Exception as exc:
            raise UIAutomationError("Failed to enumerate windows") from exc

        for window in windows:
            try:
                if needle in window.window_text().casefold():
                    return window
            except Exception:
                # A single misbehaving window (e.g. one that raises on
                # window_text() for a transient/closing process) must
                # not abort the search for every other window.
                continue

        raise WindowNotFoundError(f"No window found with title containing {title_contains!r}")

    def find_active_window(self) -> Any:
        """
        Returns the currently focused/foreground top-level window,
        resolved via the OS foreground-window handle rather than
        title matching.

        This is the mechanism Executor uses to resolve semantic
        actions (ClickElementAction/TypeIntoElementAction) against
        "whatever the user is currently looking at", without needing
        to be told a window title. It deliberately reuses the same
        technique Perception._get_active_window already relies on
        (win32gui.GetForegroundWindow()) rather than inventing a
        second way to answer the same question, injected here as
        `foreground_hwnd_provider` for testability.

        Raises WindowNotFoundError if there is no foreground window,
        or if the foreground window can't be resolved to a UI
        Automation handle (e.g. it belongs to a process UIA can't
        see).
        """
        try:
            hwnd = self._foreground_hwnd_provider()
        except Exception as exc:
            raise UIAutomationError("Failed to determine the foreground window") from exc

        if not hwnd:
            raise WindowNotFoundError("No foreground window is currently active")

        try:
            windows = self._desktop_instance().windows()
        except Exception as exc:
            raise UIAutomationError("Failed to enumerate windows") from exc

        for window in windows:
            try:
                if getattr(window, "handle", None) == hwnd:
                    return window
            except Exception:
                continue

        raise WindowNotFoundError(
            "The foreground window could not be resolved via UI Automation"
        )

    def focus_window(self, window: Any) -> None:
        """Activates/focuses the given window handle."""
        try:
            window.set_focus()
        except Exception as exc:
            raise UIAutomationError("Failed to focus window") from exc

    def list_windows(self) -> list[ElementInfo]:
        """
        Returns a snapshot of every currently open top-level window,
        for inspection/debugging — not paired with opaque handles.
        Use find_window() to get a handle to act on.
        """
        try:
            windows = self._desktop_instance().windows()
        except Exception as exc:
            raise UIAutomationError("Failed to enumerate windows") from exc
        return [self._describe(window) for window in windows]

    # ------------------------------------------------------------------
    # Elements
    # ------------------------------------------------------------------

    def enumerate_elements(self, window: Any) -> list[ElementInfo]:
        """
        Returns a snapshot of every descendant element of `window`,
        for inspection/debugging — not paired with opaque handles.
        Use find_element() to get a handle to act on.
        """
        return [self._describe(element) for element in self._descendants(window)]

    def find_element(self, window: Any, query: ElementQuery) -> Any:
        """
        Returns the first descendant of `window` matching every
        criterion set on `query`.

        Raises ElementNotFoundError if none match. An element handle
        returned here is opaque — pass it to invoke, focus_element,
        or type_into; do not inspect it directly.
        """
        for element in self._descendants(window):
            if self._matches(element, query):
                return element

        raise ElementNotFoundError(f"No element found matching {query!r}")

    def find_unique_element(self, window: Any, query: ElementQuery) -> Any:
        """
        Like find_element, but requires exactly one descendant to
        match — raising AmbiguousElementError if more than one does,
        rather than silently returning whichever happened to be
        first.

        This is the method semantic actions (ClickElementAction /
        TypeIntoElementAction) should resolve through: a bare,
        human-readable element name supplied by the planner is
        exactly the situation where two same-named controls (e.g. two
        "OK" buttons in different parts of the same window) must fail
        loudly rather than have the executor guess. find_element()
        itself is left as first-match for lower-level/general use
        where a caller has already disambiguated via other criteria
        (control_type, automation_id) and genuinely only expects/needs
        the first hit.
        """
        matches = [element for element in self._descendants(window) if self._matches(element, query)]

        if not matches:
            raise ElementNotFoundError(f"No element found matching {query!r}")
        if len(matches) > 1:
            raise AmbiguousElementError(
                f"{len(matches)} elements matched {query!r}; "
                "refine the query (e.g. add control_type or automation_id) "
                "to uniquely identify one"
            )
        return matches[0]

    def _descendants(self, window: Any) -> list[Any]:
        try:
            return list(window.descendants())
        except Exception as exc:
            raise UIAutomationError("Failed to enumerate descendants") from exc

    def _matches(self, element: Any, query: ElementQuery) -> bool:
        try:
            info = self._describe(element)
        except Exception:
            # An element that can't even be described can't be judged
            # a match; skip it rather than letting one bad control
            # abort the whole search.
            return False

        if query.name is not None and info.name != query.name:
            return False
        if query.control_type is not None and info.control_type != query.control_type:
            return False
        if query.automation_id is not None and info.automation_id != query.automation_id:
            return False
        if query.class_name is not None and info.class_name != query.class_name:
            return False
        return True

    def _describe(self, element: Any) -> ElementInfo:
        element_info = element.element_info
        return ElementInfo(
            name=element.window_text(),
            control_type=getattr(element_info, "control_type", "") or "",
            automation_id=getattr(element_info, "automation_id", "") or "",
            class_name=getattr(element_info, "class_name", "") or "",
        )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def invoke(self, element: Any) -> None:
        """
        Invokes/clicks the given element (e.g. a button), via the UIA
        Invoke pattern.
        """
        try:
            element.invoke()
        except Exception as exc:
            raise UIAutomationError("Failed to invoke element") from exc

    def focus_element(self, element: Any) -> None:
        """Focuses the given element without changing its content."""
        try:
            element.set_focus()
        except Exception as exc:
            raise UIAutomationError("Failed to focus element") from exc

    def type_into(self, element: Any, text: str, *, select_existing: bool = True) -> None:
        """
        Focuses `element`, optionally selects its existing content
        (Ctrl+A) before typing, then types `text`.

        Deliberately does not press Enter or any other key afterward
        — sequencing an Enter (or any other keyboard action) is a
        separate PressKeyAction, decided by the planner, executed by
        the executor. Coupling that here would let this method make a
        planning decision it has no business making.
        """
        if not text:
            raise ValueError("text cannot be empty")

        try:
            element.set_focus()
            if select_existing:
                element.type_keys("^a")
            element.type_keys(text, with_spaces=True)
        except Exception as exc:
            raise UIAutomationError("Failed to type into element") from exc
