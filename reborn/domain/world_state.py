from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Screenshot:
    """Raw visual capture of the desktop at a single point in time."""

    image_bytes: bytes
    width: int
    height: int
    format: str = "png"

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
