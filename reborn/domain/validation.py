"""
Input validation for strings that may originate from a language model
and later end up in a URL, a window search, or a package-manager command.

Single source of truth: Target and the new Actions both use these, so a
value that is rejected in one place can never sneak in through the other.
All checks are allow-lists (what a valid value looks like), never
deny-lists (what a bad value might contain).
"""

import re
from urllib.parse import urlparse

MAX_URL_LENGTH = 2048

# Letters, digits, space, dot, underscore, dash. Deliberately excludes every
# shell metacharacter (& | ; < > ^ % " ' ` $ ( ) and path separators).
# Must start and end with a non-space character ("Notepad " is rejected).
_APP_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._\-]{0,62}[A-Za-z0-9._\-])?")

# A bare executable file name ("spotify.exe") or an absolute Windows path to
# one. Used only for curated registry entries; never taken from a model.
_EXECUTABLE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-]{0,63}\.exe", re.IGNORECASE)
_EXECUTABLE_PATH = re.compile(
    r"[A-Za-z]:\\(?:[A-Za-z0-9 ._()\-]+\\)*[A-Za-z0-9][A-Za-z0-9 ._()\-]*\.exe",
    re.IGNORECASE,
)

MIN_WINDOW_TERM_LENGTH = 3  # shorter text matches almost any window title

# winget package identifiers look like "Publisher.Package" (one or more dots).
_WINGET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]*(?:\.[A-Za-z0-9_\-]+)+")


def is_valid_app_name(value: str) -> bool:
    return bool(_APP_NAME.fullmatch(value))


def is_valid_winget_id(value: str) -> bool:
    return len(value) <= 128 and bool(_WINGET_ID.fullmatch(value))


def is_valid_window_hint(value: str) -> bool:
    """Free text used only for matching window titles; too-short text is rejected
    because it would match nearly every window."""
    return MIN_WINDOW_TERM_LENGTH <= len(value.strip()) <= 64 and value.isprintable()


def is_valid_executable(value: str) -> bool:
    """
    A bare '*.exe' file name or an absolute path like
    'C:\\Program Files\\App\\app.exe'. No '..', no shell metacharacters,
    no quotes. The executor launches it as a single argument-list entry,
    never through a shell.
    """
    if len(value) > 260 or ".." in value:
        return False
    return bool(_EXECUTABLE_NAME.fullmatch(value) or _EXECUTABLE_PATH.fullmatch(value))


def is_safe_https_url(value: str) -> bool:
    """
    https only, no whitespace/control characters, no backslashes, and no
    userinfo section (blocks 'https://trusted.com@evil.com' style tricks).
    """
    if not value or len(value) > MAX_URL_LENGTH:
        return False
    if "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        parts = urlparse(value)
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.hostname) and "@" not in parts.netloc
