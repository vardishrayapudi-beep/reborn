import pytest

from reborn.domain.action import FocusWindowAction, InstallAppAction, OpenUrlAction
from reborn.domain.target import Target
from reborn.domain.validation import (
    is_safe_https_url,
    is_valid_app_name,
    is_valid_winget_id,
)
from reborn.domain.world_state import ActiveWindow


@pytest.mark.parametrize("url", ["https://example.com", "https://a.b.co/path?q=1&r=2"])
def test_https_urls_are_accepted(url):
    assert is_safe_https_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://example.com",                # not https
        "ftp://example.com",
        "javascript:alert(1)",
        "https://",                          # no host
        "https://trusted.com@evil.com",      # userinfo trick
        "https://exa mple.com",              # whitespace
        "https://example.com\n",             # trailing newline / control char
        "https://example.com\\evil",         # backslash
        "https://" + "a" * 2100 + ".com",    # too long
    ],
)
def test_unsafe_urls_are_rejected(url):
    assert not is_safe_https_url(url)


@pytest.mark.parametrize("value", ["Publisher.Package", "Microsoft.VisualStudioCode", "A.B.C"])
def test_valid_winget_ids(value):
    assert is_valid_winget_id(value)


@pytest.mark.parametrize(
    "value", ["nodots", "a b.c", "x.y; rm -rf /", "--id.evil", ".leading", "trailing.", "x.y\n", ""]
)
def test_invalid_winget_ids(value):
    assert not is_valid_winget_id(value)


@pytest.mark.parametrize("value", ["Notepad", "Visual Studio Code", "7-Zip", "app_v2.1"])
def test_valid_app_names(value):
    assert is_valid_app_name(value)


@pytest.mark.parametrize(
    "value", ["", "notepad & calc", "a;b", "a|b", "../x", "C:\\x", "x" * 65, "a\nb", "$(whoami)"]
)
def test_shell_metacharacters_and_paths_are_rejected_in_app_names(value):
    assert not is_valid_app_name(value)


def test_new_actions_validate_their_input():
    assert OpenUrlAction("https://example.com").url == "https://example.com"
    with pytest.raises(ValueError):
        OpenUrlAction("http://example.com")
    with pytest.raises(ValueError):
        InstallAppAction("not a package id")
    with pytest.raises(ValueError):
        FocusWindowAction("   ")


def test_target_rejects_invalid_fields():
    with pytest.raises(ValueError):
        Target(app_name="bad & name")
    with pytest.raises(ValueError):
        Target(app_name="Ok", web_url="http://insecure.example")
    with pytest.raises(ValueError):
        Target(app_name="Ok", winget_id="nodots")
    with pytest.raises(ValueError):
        Target(app_name="Ok", window_hint="   ")


def test_target_matches_title_or_process_case_insensitively():
    target = Target(app_name="Notepad")
    assert target.matches(ActiveWindow(title="Untitled - NOTEPAD", process_name="x.exe"))
    assert target.matches(ActiveWindow(title="whatever", process_name="notepad.exe"))
    assert not target.matches(ActiveWindow(title="Calculator", process_name="calc.exe"))
    assert not target.matches(None)


def test_window_hint_overrides_app_name_for_matching():
    target = Target(app_name="Some Long Product Name", window_hint="Product")
    assert target.window_term == "Product"
    assert target.matches(ActiveWindow(title="Product - Home", process_name="p.exe"))
    # the hint, not the full app name, is what gets matched
    assert not target.matches(ActiveWindow(title="Some Long Name", process_name="p.exe"))
