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
class UIElementState:
    """
    Framework-independent snapshot of a single observed UI element's
    identifying properties (name, control type, automation ID, class
    name).

    Deliberately mirrors the shape of
    reborn.services.ui_automation.ElementInfo without importing it:
    WorldState lives in the domain layer, which must not depend on
    the services layer — and by extension must never depend on
    pywinauto, even transitively. Perception is responsible for
    translating service-layer ElementInfo snapshots into these
    domain-level UIElementState objects when it builds a WorldState;
    this type has no knowledge of how those properties were obtained.

    Carries no behavior and no reference to a live control — it is a
    fact about what was observed, not a handle that can act. Acting
    on an element (clicking it, typing into it) happens through
    ClickElementAction/TypeIntoElementAction, resolved back to a real
    control by UIAutomationService at execution time, not through
    this snapshot.
    """

    name: str
    control_type: str
    automation_id: str
    class_name: str


@dataclass(frozen=True)
class WorldState:
    """
    Canonical, unified representation of observable desktop reality
    at a single point in time.

    Composed of typed sub-objects grouped by category of observable
    fact, intentionally decoupled from how Perception obtained them.
    New categories (running processes, cursor state, clipboard) are
    added as new sub-objects when Perception actually gains the
    ability to collect them — not stubbed in advance.

    Contains only facts — never assumptions, predictions, or plans.
    A fresh WorldState is produced every Perception cycle; nothing
    here is ever mutated or merged with a prior instance. WorldState
    always wins over Memory when the two disagree.

    `screenshot` is optional rather than required: structured UI
    Automation data (`ui_elements`) is the primary source of desktop
    understanding going forward, since it is dramatically cheaper to
    obtain than a screenshot interpreted by a VLM. A screenshot may
    still be present — Perception keeps capturing one by default for
    fallback perception, debugging, and future VLM use — but nothing
    in the domain layer may assume one is always available.
    `ui_elements` defaults to an empty tuple, representing "no
    structured UI state was observed" (e.g. UI Automation couldn't
    resolve the active window) — never an omitted or fabricated
    value standing in for a real observation.
    """

    captured_at: datetime
    active_window: ActiveWindow | None = None
    ui_elements: tuple[UIElementState, ...] = ()
    screenshot: Screenshot | None = None
