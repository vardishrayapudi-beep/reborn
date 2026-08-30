"""
Windows-only integration tests for UIAutomationService.

These exercise the *real* pywinauto UIA backend against whatever is
actually open on a live Windows desktop session — not fakes. They are
the analogue of the manual uia_control_test.py / uia_type_test.py
proof-of-concept scripts on the experiments branch, turned into
repeatable pytest cases rather than one-off scripts.

Deliberately kept in a separate module from test_ui_automation.py
(the pure unit tests) rather than mixed in, and marked so they are
excluded from a default `pytest` run:

    pytest                              # skips these automatically
    pytest -m windows_integration       # runs only these, on Windows

This module is expected to fail to *run* meaningfully on any non-
Windows machine or without a live desktop session (no Chrome window
open, no display) — that is expected, not a bug. The skip markers
below prevent that from being reported as a failure in environments
where these tests were never meant to execute.

Registering the `windows_integration` marker and excluding it by
default is a testing-configuration change (pyproject.toml /
pytest.ini), which is out of scope for this phase per the instruction
to keep changes focused on the UI Automation architecture — these
tests exist now so Phase 3 delivers a complete, runnable integration
suite, but wiring default-run exclusion into project config is a
follow-up, not implied to already be done.
"""

import sys

import pytest

pytestmark = [
    pytest.mark.windows_integration,
    pytest.mark.skipif(sys.platform != "win32", reason="requires a real Windows desktop session"),
]


@pytest.fixture
def service():
    from reborn.services.ui_automation import UIAutomationService

    return UIAutomationService()


def test_find_and_focus_a_real_chrome_window(service):
    from reborn.services.ui_automation import WindowNotFoundError

    try:
        window = service.find_window("Chrome")
    except WindowNotFoundError:
        pytest.skip("No Chrome window open in this desktop session")

    service.focus_window(window)


def test_enumerate_elements_of_a_real_chrome_window(service):
    from reborn.services.ui_automation import WindowNotFoundError

    try:
        window = service.find_window("Chrome")
    except WindowNotFoundError:
        pytest.skip("No Chrome window open in this desktop session")

    elements = service.enumerate_elements(window)

    assert isinstance(elements, list)
    assert any(element.control_type == "Edit" for element in elements)


def test_find_focus_and_type_into_a_real_address_bar(service):
    from reborn.services.ui_automation import ElementNotFoundError, ElementQuery, WindowNotFoundError

    try:
        window = service.find_window("Chrome")
    except WindowNotFoundError:
        pytest.skip("No Chrome window open in this desktop session")

    service.focus_window(window)

    try:
        address_bar = service.find_element(window, ElementQuery(control_type="Edit"))
    except ElementNotFoundError:
        pytest.skip("No Edit control found in this Chrome window")

    service.type_into(address_bar, "https://www.google.com")


def test_find_element_by_structured_metadata_in_real_chrome_window(service):
    """
    Verifies structured-selector resolution (this phase's actual goal)
    against a real Chrome window, not just a bare visible name.

    control_type="Edit" + class_name="OmniboxViewViews" are the
    properties empirically observed on the address bar during manual
    Windows testing reported separately (alongside
    automation_id="view_1012", which is deliberately NOT hard-coded
    into this query — automation_id values can differ across Chrome
    versions/builds/machines, so anchoring this test to one specific
    observed value would make it needlessly fragile; control_type +
    class_name are the more portable pair for this assertion).

    This test has not been executed on a real Windows machine as part
    of this phase's work — see JOURNEY.md and the final report. It
    exists so that running `pytest -m windows_integration` on Windows
    will actually exercise this specific claim the next time someone
    does have a live desktop session available.
    """
    from reborn.services.ui_automation import (
        AmbiguousElementError,
        ElementNotFoundError,
        ElementQuery,
        WindowNotFoundError,
    )

    try:
        window = service.find_window("Chrome")
    except WindowNotFoundError:
        pytest.skip("No Chrome window open in this desktop session")

    service.focus_window(window)

    query = ElementQuery(control_type="Edit", class_name="OmniboxViewViews")
    try:
        address_bar = service.find_unique_element(window, query)
    except ElementNotFoundError:
        pytest.skip("No element matching control_type=Edit, class_name=OmniboxViewViews found")
    except AmbiguousElementError:
        pytest.fail(
            "Structured query matched more than one element — this selector is not "
            "unique enough on this Chrome build; the test itself needs a more specific "
            "query (e.g. adding automation_id) rather than the production code being wrong"
        )

    # The resolved element must actually be usable, not just "found":
    # exercise the exact operation TypeIntoElementAction would perform.
    service.type_into(address_bar, "https://www.google.com")
