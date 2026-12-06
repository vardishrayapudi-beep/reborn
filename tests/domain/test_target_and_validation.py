import pytest

from reborn.domain.action import FocusWindowAction, InstallAppAction, OpenUrlAction
from reborn.domain.target import Target
from reborn.domain.validation import (
    is_safe_https_url,
    is_valid_app_name,
    is_valid_executable,
    is_valid_winget_id,
    is_valid_window_hint,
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


# --- window matching: false positives found in review ----------------------


def w(title, process="x.exe"):
    return ActiveWindow(title=title, process_name=process)


def test_terms_too_short_to_recognise_a_window_are_rejected():
    with pytest.raises(ValueError, match="too short"):
        Target(app_name="A")
    with pytest.raises(ValueError, match="too short"):
        Target(app_name="Ok")
    assert Target(app_name="Ok", window_hint="Okular")  # a longer hint rescues a short name
    assert not is_valid_window_hint("ab")


def test_title_must_contain_the_term_as_a_whole_word():
    target = Target("Notepad")
    assert target.matches(w("Untitled - Notepad"))
    assert not target.matches(w("notepad_notes.py - Visual Studio Code", "Code.exe"))
    assert not target.matches(w("Pad of Notes"))


def test_a_terminal_echoing_the_goal_does_not_count_as_the_app():
    target = Target("Notepad")
    for process in ("WindowsTerminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe"):
        assert not target.matches(w("python main.py Open Notepad", process))


def test_a_terminal_app_is_still_found_by_its_process_name():
    assert Target("Windows Terminal").matches(w("anything", "WindowsTerminal.exe"))


def test_process_name_must_equal_the_term_not_merely_contain_it():
    assert Target("Notepad").matches(w("x", "notepad.exe"))
    assert not Target("Note").matches(w("x", "notepad.exe"))  # substring no longer matches


# --- stricter validation ---------------------------------------------------


@pytest.mark.parametrize("value", ["Notepad ", " Notepad", "x" * 64 + " "])
def test_app_names_with_leading_or_trailing_space_are_rejected(value):
    assert not is_valid_app_name(value)


@pytest.mark.parametrize("value", ["spotify.exe", "App-1.2.EXE", "C:\\Program Files\\Spotify\\spotify.exe",
                                   "C:\\Program Files (x86)\\App\\a.exe"])
def test_valid_executables(value):
    assert is_valid_executable(value)


@pytest.mark.parametrize(
    "value",
    ["", "spotify", "a b.exe", "x & calc.exe", "a;b.exe", "..\\evil.exe", "C:\\..\\evil.exe",
     "C:\\x\\a.exe & del y", "\\\\server\\share\\a.exe", "/usr/bin/a.exe", "cmd.exe /c calc", "a.exe\n"],
)
def test_invalid_executables(value):
    assert not is_valid_executable(value)


def test_target_validates_executable():
    assert Target("Spotify", executable="spotify.exe").executable == "spotify.exe"
    with pytest.raises(ValueError, match="executable"):
        Target("Spotify", executable="spotify.exe & del x")
