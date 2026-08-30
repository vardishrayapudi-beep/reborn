import pytest

from reborn.services.ui_automation import (
    AmbiguousElementError,
    ElementInfo,
    ElementNotFoundError,
    ElementQuery,
    UIAutomationError,
    UIAutomationService,
    WindowNotFoundError,
)


class FakeElementInfo:
    """Duck-types pywinauto's element_info (control_type/automation_id/class_name)."""

    def __init__(self, control_type="", automation_id="", class_name=""):
        self.control_type = control_type
        self.automation_id = automation_id
        self.class_name = class_name


class FakeControl:
    """
    Duck-types the subset of a pywinauto control wrapper this service
    depends on: window_text(), element_info, descendants(),
    set_focus(), invoke(), type_keys(). Used for both "windows" and
    "elements" — pywinauto doesn't meaningfully distinguish the two at
    this interface level either.
    """

    def __init__(
        self,
        text="",
        control_type="",
        automation_id="",
        class_name="",
        children=None,
        handle=None,
        fail_window_text=False,
        fail_descendants=False,
        fail_invoke=False,
        fail_focus=False,
        fail_type=False,
    ):
        self._text = text
        self.element_info = FakeElementInfo(control_type, automation_id, class_name)
        self._children = children or []
        self.handle = handle
        self._fail_window_text = fail_window_text
        self._fail_descendants = fail_descendants
        self._fail_invoke = fail_invoke
        self._fail_focus = fail_focus
        self._fail_type = fail_type
        self.focus_calls = 0
        self.invoke_calls = 0
        self.typed_keys: list[str] = []

    def window_text(self):
        if self._fail_window_text:
            raise RuntimeError("boom")
        return self._text

    def descendants(self):
        if self._fail_descendants:
            raise RuntimeError("boom")
        return self._children

    def set_focus(self):
        if self._fail_focus:
            raise RuntimeError("boom")
        self.focus_calls += 1

    def invoke(self):
        if self._fail_invoke:
            raise RuntimeError("boom")
        self.invoke_calls += 1

    def type_keys(self, keys, with_spaces=False):
        if self._fail_type:
            raise RuntimeError("boom")
        self.typed_keys.append(keys)


class FakeDesktop:
    """Duck-types pywinauto's Desktop: only .windows() is used."""

    def __init__(self, windows=None, fail=False):
        self._windows = windows or []
        self._fail = fail

    def windows(self):
        if self._fail:
            raise RuntimeError("boom")
        return self._windows


def make_service(desktop: FakeDesktop, foreground_hwnd_provider=None) -> UIAutomationService:
    return UIAutomationService(
        desktop_factory=lambda: desktop,
        foreground_hwnd_provider=foreground_hwnd_provider,
    )


# ----------------------------------------------------------------------
# find_window
# ----------------------------------------------------------------------


def test_find_window_matches_case_insensitive_substring():
    youtube = FakeControl(text="YouTube - Google Chrome")
    other = FakeControl(text="Notepad")
    service = make_service(FakeDesktop(windows=[other, youtube]))

    found = service.find_window("youtube")

    assert found is youtube


def test_find_window_raises_when_no_match():
    service = make_service(FakeDesktop(windows=[FakeControl(text="Notepad")]))

    with pytest.raises(WindowNotFoundError):
        service.find_window("YouTube")


def test_find_window_rejects_empty_query():
    service = make_service(FakeDesktop(windows=[]))

    with pytest.raises(ValueError):
        service.find_window("   ")


def test_find_window_skips_window_that_raises_on_window_text():
    broken = FakeControl(fail_window_text=True)
    good = FakeControl(text="YouTube - Google Chrome")
    service = make_service(FakeDesktop(windows=[broken, good]))

    found = service.find_window("youtube")

    assert found is good


def test_find_window_wraps_enumeration_failure():
    service = make_service(FakeDesktop(fail=True))

    with pytest.raises(UIAutomationError):
        service.find_window("anything")


# ----------------------------------------------------------------------
# find_active_window
# ----------------------------------------------------------------------


def test_find_active_window_matches_by_handle():
    other = FakeControl(text="Notepad", handle=111)
    chrome = FakeControl(text="Chrome", handle=222)
    service = make_service(FakeDesktop(windows=[other, chrome]), foreground_hwnd_provider=lambda: 222)

    found = service.find_active_window()

    assert found is chrome


def test_find_active_window_raises_when_no_foreground_window():
    service = make_service(FakeDesktop(windows=[]), foreground_hwnd_provider=lambda: None)

    with pytest.raises(WindowNotFoundError):
        service.find_active_window()


def test_find_active_window_raises_when_handle_not_found_among_windows():
    other = FakeControl(text="Notepad", handle=111)
    service = make_service(FakeDesktop(windows=[other]), foreground_hwnd_provider=lambda: 999)

    with pytest.raises(WindowNotFoundError):
        service.find_active_window()


def test_find_active_window_wraps_hwnd_provider_failure():
    def failing_provider():
        raise RuntimeError("no display")

    service = make_service(FakeDesktop(windows=[]), foreground_hwnd_provider=failing_provider)

    with pytest.raises(UIAutomationError):
        service.find_active_window()


def test_find_active_window_skips_window_that_raises_on_handle_access():
    class BrokenHandleControl(FakeControl):
        @property
        def handle(self):
            raise RuntimeError("boom")

        @handle.setter
        def handle(self, value):
            pass

    broken = BrokenHandleControl(text="Broken")
    good = FakeControl(text="Chrome", handle=222)
    service = make_service(FakeDesktop(windows=[broken, good]), foreground_hwnd_provider=lambda: 222)

    found = service.find_active_window()

    assert found is good


# ----------------------------------------------------------------------
# focus_window / list_windows
# ----------------------------------------------------------------------


def test_focus_window_calls_set_focus():
    window = FakeControl(text="Notepad")
    service = make_service(FakeDesktop())

    service.focus_window(window)

    assert window.focus_calls == 1


def test_focus_window_wraps_failure():
    window = FakeControl(text="Notepad", fail_focus=True)
    service = make_service(FakeDesktop())

    with pytest.raises(UIAutomationError):
        service.focus_window(window)


def test_list_windows_returns_element_info_snapshots():
    window = FakeControl(text="Notepad", control_type="Window", class_name="Notepad")
    service = make_service(FakeDesktop(windows=[window]))

    result = service.list_windows()

    assert result == [ElementInfo(name="Notepad", control_type="Window", automation_id="", class_name="Notepad")]


# ----------------------------------------------------------------------
# enumerate_elements / find_element
# ----------------------------------------------------------------------


def test_enumerate_elements_describes_every_descendant():
    child_a = FakeControl(text="Search", control_type="Button")
    child_b = FakeControl(text="", control_type="Edit", automation_id="addressbar")
    window = FakeControl(text="Chrome", children=[child_a, child_b])
    service = make_service(FakeDesktop())

    result = service.enumerate_elements(window)

    assert result == [
        ElementInfo(name="Search", control_type="Button", automation_id="", class_name=""),
        ElementInfo(name="", control_type="Edit", automation_id="addressbar", class_name=""),
    ]


def test_enumerate_elements_wraps_descendants_failure():
    window = FakeControl(fail_descendants=True)
    service = make_service(FakeDesktop())

    with pytest.raises(UIAutomationError):
        service.enumerate_elements(window)


def test_find_element_matches_on_name_alone():
    search_button = FakeControl(text="Search", control_type="Button")
    window = FakeControl(children=[search_button])
    service = make_service(FakeDesktop())

    found = service.find_element(window, ElementQuery(name="Search"))

    assert found is search_button


def test_find_element_disambiguates_same_name_by_control_type():
    # Two elements share the visible text "OK" — the exact scenario
    # ElementQuery exists to handle, which name-only matching cannot.
    ok_button = FakeControl(text="OK", control_type="Button")
    ok_menu_item = FakeControl(text="OK", control_type="MenuItem")
    window = FakeControl(children=[ok_menu_item, ok_button])
    service = make_service(FakeDesktop())

    found = service.find_element(window, ElementQuery(name="OK", control_type="Button"))

    assert found is ok_button


def test_find_element_matches_by_automation_id_only():
    address_bar = FakeControl(text="", control_type="Edit", automation_id="addressbar")
    other_edit = FakeControl(text="", control_type="Edit", automation_id="searchbox")
    window = FakeControl(children=[other_edit, address_bar])
    service = make_service(FakeDesktop())

    found = service.find_element(window, ElementQuery(automation_id="addressbar"))

    assert found is address_bar


def test_find_element_raises_when_no_match():
    window = FakeControl(children=[FakeControl(text="Cancel")])
    service = make_service(FakeDesktop())

    with pytest.raises(ElementNotFoundError):
        service.find_element(window, ElementQuery(name="Search"))


def test_find_element_skips_descendant_that_fails_to_describe():
    broken = FakeControl(fail_window_text=True)
    target = FakeControl(text="Search", control_type="Button")
    window = FakeControl(children=[broken, target])
    service = make_service(FakeDesktop())

    found = service.find_element(window, ElementQuery(name="Search"))

    assert found is target


def test_element_query_rejects_empty_criteria():
    with pytest.raises(ValueError):
        ElementQuery()


# ----------------------------------------------------------------------
# find_unique_element
# ----------------------------------------------------------------------


def test_find_unique_element_returns_the_single_match():
    search_button = FakeControl(text="Search", control_type="Button")
    window = FakeControl(children=[search_button])
    service = make_service(FakeDesktop())

    found = service.find_unique_element(window, ElementQuery(name="Search"))

    assert found is search_button


def test_find_unique_element_raises_ambiguous_when_multiple_match():
    first_ok = FakeControl(text="OK", control_type="Button")
    second_ok = FakeControl(text="OK", control_type="Button")
    window = FakeControl(children=[first_ok, second_ok])
    service = make_service(FakeDesktop())

    with pytest.raises(AmbiguousElementError):
        service.find_unique_element(window, ElementQuery(name="OK"))


def test_find_unique_element_ambiguity_resolved_by_refining_query():
    # The escape hatch the AmbiguousElementError message points to:
    # adding control_type disambiguates what name alone could not.
    ok_button = FakeControl(text="OK", control_type="Button")
    ok_menu_item = FakeControl(text="OK", control_type="MenuItem")
    window = FakeControl(children=[ok_menu_item, ok_button])
    service = make_service(FakeDesktop())

    found = service.find_unique_element(window, ElementQuery(name="OK", control_type="Button"))

    assert found is ok_button


def test_find_unique_element_disambiguates_same_name_by_automation_id():
    # Two controls sharing an identical (or in this case, both blank)
    # visible name — realistic for Chrome, where several toolbar
    # controls report no window_text() at all — but with distinct,
    # stable automation_id values. This is exactly the scenario a
    # bare-name ElementQuery cannot resolve at all, and a structured
    # selector exists to handle.
    address_bar = FakeControl(text="", control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews")
    search_box = FakeControl(text="", control_type="Edit", automation_id="view_2048", class_name="OmniboxViewViews")
    window = FakeControl(children=[search_box, address_bar])
    service = make_service(FakeDesktop())

    found = service.find_unique_element(
        window, ElementQuery(control_type="Edit", automation_id="view_1012", class_name="OmniboxViewViews")
    )

    assert found is address_bar


def test_find_unique_element_raises_not_found_when_no_match():
    window = FakeControl(children=[FakeControl(text="Cancel")])
    service = make_service(FakeDesktop())

    with pytest.raises(ElementNotFoundError):
        service.find_unique_element(window, ElementQuery(name="Search"))


# ----------------------------------------------------------------------
# invoke / focus_element / type_into
# ----------------------------------------------------------------------


def test_invoke_calls_element_invoke():
    button = FakeControl(text="Search")
    service = make_service(FakeDesktop())

    service.invoke(button)

    assert button.invoke_calls == 1


def test_invoke_wraps_failure():
    button = FakeControl(text="Search", fail_invoke=True)
    service = make_service(FakeDesktop())

    with pytest.raises(UIAutomationError):
        service.invoke(button)


def test_focus_element_calls_set_focus():
    field = FakeControl(text="")
    service = make_service(FakeDesktop())

    service.focus_element(field)

    assert field.focus_calls == 1


def test_focus_element_wraps_failure():
    field = FakeControl(text="", fail_focus=True)
    service = make_service(FakeDesktop())

    with pytest.raises(UIAutomationError):
        service.focus_element(field)


def test_type_into_focuses_selects_existing_then_types_by_default():
    field = FakeControl(text="")
    service = make_service(FakeDesktop())

    service.type_into(field, "https://google.com")

    assert field.focus_calls == 1
    assert field.typed_keys == ["^a", "https://google.com"]


def test_type_into_without_selecting_existing_text():
    field = FakeControl(text="")
    service = make_service(FakeDesktop())

    service.type_into(field, "https://google.com", select_existing=False)

    assert field.typed_keys == ["https://google.com"]


def test_type_into_rejects_empty_text():
    field = FakeControl(text="")
    service = make_service(FakeDesktop())

    with pytest.raises(ValueError):
        service.type_into(field, "")


def test_type_into_wraps_failure():
    field = FakeControl(text="", fail_type=True)
    service = make_service(FakeDesktop())

    with pytest.raises(UIAutomationError):
        service.type_into(field, "hello")


# ----------------------------------------------------------------------
# desktop factory
# ----------------------------------------------------------------------


def test_desktop_factory_is_called_lazily_and_cached():
    calls = []

    def factory():
        calls.append(1)
        return FakeDesktop(windows=[FakeControl(text="Notepad")])

    service = UIAutomationService(desktop_factory=factory)
    assert calls == []  # not called at construction time

    service.list_windows()
    service.list_windows()

    assert len(calls) == 1  # cached after first real use


def test_wraps_desktop_factory_initialization_failure():
    def failing_factory():
        raise RuntimeError("no display")

    service = UIAutomationService(desktop_factory=failing_factory)

    with pytest.raises(UIAutomationError):
        service.list_windows()
