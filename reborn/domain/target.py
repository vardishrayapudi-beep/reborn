from dataclasses import dataclass

from reborn.domain.validation import (
    is_safe_https_url,
    is_valid_app_name,
    is_valid_winget_id,
    is_valid_window_hint,
)
from reborn.domain.world_state import ActiveWindow


@dataclass(frozen=True)
class Target:
    """
    The application (or web equivalent) a Goal needs to be open.

    Pure data. Every field is validated at construction, so a Target that
    exists is safe to turn into a launch command, a URL, or an install
    command. The optional fields decide which Strategies can exist for it:
    no web_url -> no web route; no winget_id -> no install route.

    window_hint is the text the app's window (or its web page) normally
    shows in its title bar. It is how REBORN verifies, cheaply and without
    an LLM call, that a strategy actually produced the target.
    """

    app_name: str
    web_url: str | None = None
    winget_id: str | None = None
    window_hint: str | None = None

    def __post_init__(self) -> None:
        if not is_valid_app_name(self.app_name):
            raise ValueError(f"Invalid app_name: {self.app_name!r}")
        if self.web_url is not None and not is_safe_https_url(self.web_url):
            raise ValueError(f"Invalid web_url (https only): {self.web_url!r}")
        if self.winget_id is not None and not is_valid_winget_id(self.winget_id):
            raise ValueError(f"Invalid winget_id: {self.winget_id!r}")
        if self.window_hint is not None and not is_valid_window_hint(self.window_hint):
            raise ValueError(f"Invalid window_hint: {self.window_hint!r}")

    @property
    def window_term(self) -> str:
        return self.window_hint if self.window_hint else self.app_name

    def matches(self, window: ActiveWindow | None) -> bool:
        """
        True if the active window looks like this target (case-insensitive
        substring on title or process name). A heuristic, not proof: a very
        short or generic window_term can match unrelated windows.
        """
        if window is None:
            return False
        term = self.window_term.lower()
        return term in window.title.lower() or term in window.process_name.lower()
