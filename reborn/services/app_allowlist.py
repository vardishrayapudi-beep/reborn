from collections.abc import Mapping

from reborn.services.execution_error import ExecutionError

# Friendly name (what the Planner/LLM may say) -> executable actually launched.
# Keys are lowercase with no ".exe" suffix; see normalize_app_name().
#
# This is deliberately a short, explicit allowlist. The app name comes from
# an LLM that is looking at an untrusted screen, so it must never be handed
# to a shell or used as an arbitrary command. To allow more apps, pass your
# own mapping to Executor(allowed_apps=...).
DEFAULT_ALLOWED_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "mspaint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
}


def normalize_app_name(name: str) -> str:
    """Lowercases, trims, and strips a trailing '.exe' so 'Notepad.EXE' == 'notepad'."""
    key = name.strip().lower()
    if key.endswith(".exe"):
        key = key[: -len(".exe")]
    return key


def normalize_allowlist(allowed: Mapping[str, str]) -> dict[str, str]:
    return {normalize_app_name(name): exe for name, exe in allowed.items()}


def resolve_app(app_name: str, allowed: Mapping[str, str]) -> str:
    """
    Returns the executable for an allowlisted app name.

    `allowed` must already be normalized (see normalize_allowlist).
    Raises ExecutionError for anything not on the list - including
    shell-injection attempts like 'notepad & del x', which can never
    match a key.
    """
    try:
        return allowed[normalize_app_name(app_name)]
    except KeyError:
        raise ExecutionError(
            f"App {app_name!r} is not on the allowlist. "
            f"Allowed: {', '.join(sorted(allowed))}"
        ) from None
