import pytest

from reborn.services.app_allowlist import (
    DEFAULT_ALLOWED_APPS,
    normalize_allowlist,
    normalize_app_name,
    resolve_app,
)
from reborn.services.execution_error import ExecutionError


def test_normalize_app_name_lowercases_trims_and_strips_exe():
    assert normalize_app_name("  Notepad.EXE ") == "notepad"


def test_resolve_app_returns_executable_for_allowed_name():
    allowed = normalize_allowlist(DEFAULT_ALLOWED_APPS)
    assert resolve_app("Calculator", allowed) == "calc.exe"


def test_resolve_app_raises_for_unknown_name_and_lists_allowed():
    allowed = normalize_allowlist(DEFAULT_ALLOWED_APPS)
    with pytest.raises(ExecutionError, match="not on the allowlist"):
        resolve_app("cmd", allowed)
