import re
from dataclasses import dataclass

from reborn.domain.validation import (
    MIN_WINDOW_TERM_LENGTH,
    is_safe_https_url,
    is_valid_app_name,
    is_valid_executable,
    is_valid_winget_id,
    is_valid_window_hint,
)
from reborn.domain.world_state import ActiveWindow

# Terminal hosts echo the command being run in their title bar (REBORN's own
# terminal shows "python main.py Open Notepad"), so for these windows only the
# process name may count as a match, never the title.
_TERMINAL_PROCESSES = frozenset(
    {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole"}
)


def _squash(text: str) -> str:
    """Lowercase with spaces, dots, dashes and underscores removed, so
    'Windows Terminal' equals 'WindowsTerminal'."""
    return re.sub(r"[\s._\-]+", "", text.lower())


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

    executable is how to start the app when it is not one of the built-in
    launchable apps: a bare '*.exe' name or an absolute path. It is only ever
    set from the curated registry (never from a model) and is what lets the
    Executor launch it, so an approved install can actually be opened.
    """

    app_name: str
    web_url: str | None = None
    winget_id: str | None = None
    window_hint: str | None = None
    executable: str | None = None

    def __post_init__(self) -> None:
        if not is_valid_app_name(self.app_name):
            raise ValueError(f"Invalid app_name: {self.app_name!r}")
        if self.web_url is not None and not is_safe_https_url(self.web_url):
            raise ValueError(f"Invalid web_url (https only): {self.web_url!r}")
        if self.winget_id is not None and not is_valid_winget_id(self.winget_id):
            raise ValueError(f"Invalid winget_id: {self.winget_id!r}")
        if self.window_hint is not None and not is_valid_window_hint(self.window_hint):
            raise ValueError(f"Invalid window_hint: {self.window_hint!r}")
        if self.executable is not None and not is_valid_executable(self.executable):
            raise ValueError(f"Invalid executable: {self.executable!r}")
        if len(self.window_term.strip()) < MIN_WINDOW_TERM_LENGTH:
            raise ValueError(
                f"{self.window_term!r} is too short to recognise the app's window; "
                f"give a window_hint of at least {MIN_WINDOW_TERM_LENGTH} characters"
            )

    @property
    def window_term(self) -> str:
        return self.window_hint if self.window_hint else self.app_name

    def matches(self, window: ActiveWindow | None) -> bool:
        """
        True if the active window looks like this target. A heuristic, not
        proof. A match is either:
          - the process name equals the term (ignoring case, spaces and
            '.exe': 'WindowsTerminal.exe' == 'Windows Terminal'), or
          - the term appears in the title as a whole word ('notepad.py' in an
            editor still matches, but 'notepad_notes.py' does not).
        Terminal windows are matched by process only, since their titles echo
        whatever command is running. Terms shorter than 3 characters are
        rejected at construction because they would match almost anything.
        """
        if window is None:
            return False
        process = window.process_name.lower()
        if process.endswith(".exe"):
            process = process[: -len(".exe")]
        term = self.window_term.strip()
        if _squash(term) == _squash(process):
            return True
        if _squash(process) in _TERMINAL_PROCESSES:
            return False
        return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", window.title, re.IGNORECASE) is not None
