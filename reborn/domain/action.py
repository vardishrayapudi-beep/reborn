from dataclasses import dataclass

from reborn.domain.validation import is_safe_https_url, is_valid_winget_id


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
class OpenUrlAction:
    """Opens an https URL in the default browser."""

    url: str

    def __post_init__(self) -> None:
        if not is_safe_https_url(self.url):
            raise ValueError(f"OpenUrlAction url must be a safe https URL: {self.url!r}")


@dataclass(frozen=True)
class FocusWindowAction:
    """Brings an existing top-level window to the foreground, matched by a
    case-insensitive substring of its title."""

    title_contains: str

    def __post_init__(self) -> None:
        if not self.title_contains.strip():
            raise ValueError("FocusWindowAction title_contains cannot be empty")


@dataclass(frozen=True)
class InstallAppAction:
    """Installs a package through winget by exact package id. Irreversible:
    callers must obtain explicit human confirmation before executing it."""

    winget_id: str

    def __post_init__(self) -> None:
        if not is_valid_winget_id(self.winget_id):
            raise ValueError(f"InstallAppAction winget_id is invalid: {self.winget_id!r}")


# A Union, not a common base class: each Action variant carries no
# shared behavior, only shared "is exactly one executable operation"
# semantics. An empty marker base class would be an abstraction with
# nothing in it — the kind of unnecessary indirection the project
# principles explicitly warn against. Executor will discriminate via
# isinstance/match, which works fine against a Union.
Action = (
    ClickAction
    | TypeAction
    | PressKeyAction
    | OpenAppAction
    | WaitAction
    | OpenUrlAction
    | FocusWindowAction
    | InstallAppAction
)
