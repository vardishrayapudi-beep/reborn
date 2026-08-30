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
class ClickElementAction:
    """
    Identifies a UI element semantically (by a descriptive reference
    such as its accessible name) and invokes/clicks it.

    Deliberately framework-independent: `element` is a plain string
    describing what to find, not a coordinate and not a pywinauto
    object. Resolving that description into an actual control is the
    job of whatever UI Automation service later executes this action
    — this dataclass carries no knowledge of how that resolution
    happens, matching the same boundary ClickAction already keeps
    from pyautogui.
    """

    element: str

    def __post_init__(self) -> None:
        if not self.element.strip():
            raise ValueError("ClickElementAction element cannot be empty")


@dataclass(frozen=True)
class TypeIntoElementAction:
    """
    Identifies a UI input element semantically, focuses it, and types
    text into it.

    Like ClickElementAction, `element` is a plain descriptive string,
    not a framework-specific handle. `text` follows the same
    non-empty contract as TypeAction.
    """

    element: str
    text: str

    def __post_init__(self) -> None:
        if not self.element.strip():
            raise ValueError("TypeIntoElementAction element cannot be empty")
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
Action = (
    ClickAction
    | TypeAction
    | PressKeyAction
    | OpenAppAction
    | WaitAction
    | ClickElementAction
    | TypeIntoElementAction
)
