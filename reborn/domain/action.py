from dataclasses import dataclass


@dataclass(frozen=True)
class ClickAction:
    """A single mouse click at an absolute screen coordinate."""

    x: int
    y: int

    def __post_init__(self) -> None:
        if self.x < 0 or self.y < 0:
            raise ValueError("ClickAction coordinates must be non-negative")


@dataclass(frozen=True)
class TypeAction:
    """Types literal text into the currently focused input."""

    text: str

    def __post_init__(self) -> None:
        if not self.text:
            raise ValueError("TypeAction text cannot be empty")


@dataclass(frozen=True)
class PressKeyAction:
    """Presses a single key or key combination (e.g. 'enter', 'ctrl+c')."""

    key: str

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise ValueError("PressKeyAction key cannot be empty")


@dataclass(frozen=True)
class OpenAppAction:
    """Launches or focuses an application by name."""

    app_name: str

    def __post_init__(self) -> None:
        if not self.app_name.strip():
            raise ValueError("OpenAppAction app_name cannot be empty")


@dataclass(frozen=True)
class WaitAction:
    """Pauses execution for a fixed duration, in seconds."""

    seconds: float

    def __post_init__(self) -> None:
        if self.seconds <= 0:
            raise ValueError("WaitAction seconds must be positive")


@dataclass(frozen=True)
class ElementSelector:
    """
    Domain-level, framework-independent structured criteria for
    locating a UI element by its identifying properties, rather than
    solely its visible name.

    Mirrors the shape of reborn.services.ui_automation.ElementQuery
    without importing it — the exact same reasoning as
    world_state.UIElementState mirroring
    reborn.services.ui_automation.ElementInfo: the domain layer must
    never depend on the services layer, and therefore never on
    pywinauto, even transitively. Executor is the boundary that
    converts an ElementSelector into a service-layer ElementQuery,
    the same role Perception already plays converting ElementInfo
    into UIElementState in the opposite direction.

    Same AND-matching semantics as ElementQuery: every field set must
    match, and at least one field must be set.

    Exists because a bare visible name is often not a stable
    reference to the same control over time — for example, Chrome's
    address bar reports the current URL as its name, which changes on
    every navigation. `automation_id`/`control_type`/`class_name` are
    identifying properties of the control itself, not its transient
    displayed content, and remain valid across whatever content the
    control currently shows.
    """

    name: str | None = None
    control_type: str | None = None
    automation_id: str | None = None
    class_name: str | None = None

    def __post_init__(self) -> None:
        if not any((self.name, self.control_type, self.automation_id, self.class_name)):
            raise ValueError("ElementSelector requires at least one matching criterion")


@dataclass(frozen=True)
class ClickElementAction:
    """
    Identifies a target element and invokes/clicks it.

    The target can be identified two ways, and at least one must be
    given:
    - `element`: a plain visible-name string (the original design —
      simple, but unreliable when a control's visible text changes
      over time).
    - `selector`: a structured ElementSelector (control_type/
      automation_id/class_name/name), which remains a valid reference
      even if the control's displayed content changes.

    When `selector` is given, it is used for resolution — it is the
    more reliable reference. `element` remains meaningful even
    alongside a selector, as a human-readable label for logs/traces;
    it is never required to also be accurate in that case.

    `element` defaults to `""` (rather than being removed) so that
    the original `ClickElementAction("Search")` construction keeps
    working completely unchanged — this is an additive evolution of
    the original design, not a breaking one.

    Deliberately framework-independent either way: neither `element`
    nor `selector` carries any knowledge of pywinauto or how
    resolution happens — that remains Executor's and
    UIAutomationService's job, matching the same boundary ClickAction
    already keeps from pyautogui.
    """

    element: str = ""
    selector: ElementSelector | None = None

    def __post_init__(self) -> None:
        if not self.element.strip() and self.selector is None:
            raise ValueError(
                "ClickElementAction requires a non-empty element name or a selector"
            )


@dataclass(frozen=True)
class TypeIntoElementAction:
    """
    Identifies a target input element, focuses it, and types text
    into it.

    Target identification follows the exact same `element`/`selector`
    rules as ClickElementAction — see that class's docstring. `text`
    keeps its original, unconditional non-empty contract regardless
    of how the target is identified.
    """

    element: str = ""
    text: str = ""
    selector: ElementSelector | None = None

    def __post_init__(self) -> None:
        if not self.element.strip() and self.selector is None:
            raise ValueError(
                "TypeIntoElementAction requires a non-empty element name or a selector"
            )
        if not self.text:
            raise ValueError("TypeIntoElementAction text cannot be empty")


# A Union, not a common base class: each Action variant carries no
# shared behavior, only shared "is exactly one executable operation"
# semantics. An empty marker base class would be an abstraction with
# nothing in it — the kind of unnecessary indirection the project
# principles explicitly warn against. Executor will discriminate via
# isinstance/match, which works fine against a Union.
#
# ClickElementAction/TypeIntoElementAction are semantic UI actions,
# added alongside the original coordinate/keystroke-level actions —
# not replacing them. Coordinate-based ClickAction remains the
# fallback for situations where semantic UI automation is unavailable.
#
# ElementSelector is not itself an Action — it's a component that can
# optionally be attached to ClickElementAction/TypeIntoElementAction
# to identify their target more reliably than a bare visible name.
Action = (
    ClickAction
    | TypeAction
    | PressKeyAction
    | OpenAppAction
    | WaitAction
    | ClickElementAction
    | TypeIntoElementAction
)
