from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Screenshot:
    """Raw visual capture of the desktop at a single point in time."""

    image_bytes: bytes
    width: int
    height: int
    format: str = "png"
    origin_x: int = 0
    origin_y: int = 0

    def __repr__(self) -> str:
        # Avoid dumping raw image bytes into logs/tracebacks.
        return (
            f"Screenshot(width={self.width}, height={self.height}, "
            f"format={self.format!r}, image_bytes=<{len(self.image_bytes)} bytes>)"
        )


@dataclass(frozen=True)
class ActiveWindow:
    """Metadata about the currently focused application window, when determinable."""

    title: str
    process_name: str


@dataclass(frozen=True)
class WorldState:
    """
    Canonical, unified representation of observable desktop reality
    at a single point in time.

    Composed of typed sub-objects grouped by category of observable
    fact, intentionally decoupled from how Perception obtained them.
    New categories (UI element tree, OCR, running processes, cursor
    state, clipboard) are added as new sub-objects when Perception
    actually gains the ability to collect them — not stubbed in
    advance.

    Contains only facts — never assumptions, predictions, or plans.
    A fresh WorldState is produced every Perception cycle; nothing
    here is ever mutated or merged with a prior instance. WorldState
    always wins over Memory when the two disagree.
    """

    captured_at: datetime
    screenshot: Screenshot
    active_window: ActiveWindow | None = None


@dataclass(frozen=True)
class AccessibleElement:
    index: int
    parent: int
    depth: int
    control_type: str
    name: str = field(repr=False)
    value: str = field(repr=False)
    bounds: tuple[int, int, int, int] | None = None
    enabled: bool | None = None
    offscreen: bool | None = None
    password: bool | None = None


@dataclass(frozen=True)
class AccessibilityState:
    elements: tuple[AccessibleElement, ...] = field(repr=False)
    errors: int
    truncated: bool
    scan_seconds: float


@dataclass(frozen=True)
class VisualText:
    text: str = field(repr=False)
    bounds: tuple[int, int, int, int]
    confidence: float


@dataclass(frozen=True)
class VisualState:
    words: tuple[VisualText, ...] = field(repr=False)
    status: str = "ok"
    engine: str = "tesseract"


@dataclass(frozen=True)
class DesktopWorldState:
    """Experimental local observation; no implied atomicity or semantic understanding.

    Separate from legacy WorldState, whose consumers require a screenshot.
    Missing modalities are explicit. Unavailable observations retain diagnostics
    only, not stale window data.
    """
    captured_at: datetime
    mode: str
    active_window: ActiveWindow | None = field(default=None, repr=False)
    window_handle: int | None = None
    process_id: int | None = None
    accessibility: AccessibilityState | None = field(default=None, repr=False)
    screenshot: Screenshot | None = field(default=None, repr=False)
    reasons: tuple[str, ...] = ()
    attempts: int = 0
    elapsed: float = 0.0
    scan_counts: tuple[int, ...] = ()
    visual: VisualState | None = field(default=None, repr=False)
