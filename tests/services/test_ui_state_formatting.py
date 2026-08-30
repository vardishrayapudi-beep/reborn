from reborn.domain.world_state import UIElementState
from reborn.services.ui_state_formatting import format_ui_elements_for_prompt


def make_element(**overrides) -> UIElementState:
    defaults = dict(name="Search", control_type="Button", automation_id="", class_name="")
    defaults.update(overrides)
    return UIElementState(**defaults)


def test_format_empty_elements_returns_placeholder_text():
    result = format_ui_elements_for_prompt(())
    assert "No structured UI elements observed" in result


def test_format_includes_name_and_control_type():
    result = format_ui_elements_for_prompt((make_element(name="Search", control_type="Button"),))
    assert "Search" in result
    assert "Button" in result


def test_format_includes_automation_id_when_present():
    element = make_element(name="", control_type="Edit", automation_id="addressbar")
    result = format_ui_elements_for_prompt((element,))
    assert "addressbar" in result


def test_format_handles_multiple_elements():
    elements = (
        make_element(name="Search", control_type="Button"),
        make_element(name="", control_type="Edit", automation_id="addressbar"),
    )
    result = format_ui_elements_for_prompt(elements)
    assert "Search" in result
    assert "addressbar" in result


def test_format_omits_empty_fields_gracefully():
    # An element with only a control_type (no name/automation_id/class_name)
    # must not render as empty quotes or crash — just fewer descriptors.
    element = make_element(name="", control_type="Pane", automation_id="", class_name="")
    result = format_ui_elements_for_prompt((element,))
    assert "Pane" in result


def test_format_states_source_is_ui_automation_not_screenshot():
    result = format_ui_elements_for_prompt((make_element(),))
    assert "UI Automation" in result
