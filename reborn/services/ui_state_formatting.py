from reborn.domain.world_state import UIElementState


def format_ui_elements_for_prompt(elements: tuple[UIElementState, ...]) -> str:
    """
    Formats structured UI elements into a short block of prompt text.

    Shared by GoalEvaluator and Planner rather than duplicated in
    both, following the same "extract on the second real occurrence"
    principle already used for format_memories_for_prompt.

    Exists specifically so both prompts can ground themselves in
    structured UI Automation data even when no screenshot is present
    on WorldState (screenshot is now optional — see world_state.py):
    a reasoning model told "the address bar (Edit control) is present
    and empty" can plan/evaluate correctly without ever seeing an
    image. When a screenshot is also present, this text supplements
    it rather than replacing it — nothing here tells the model to
    ignore the image.
    """
    if not elements:
        return "No structured UI elements observed."

    lines = ["Observed UI elements (from UI Automation, not a screenshot):"]
    for element in elements:
        descriptors = []
        if element.name:
            descriptors.append(f'name="{element.name}"')
        if element.control_type:
            descriptors.append(f"control_type={element.control_type}")
        if element.automation_id:
            descriptors.append(f'automation_id="{element.automation_id}"')
        if element.class_name:
            descriptors.append(f'class_name="{element.class_name}"')
        lines.append(f"- {', '.join(descriptors) if descriptors else '(unnamed element)'}")
    return "\n".join(lines)
