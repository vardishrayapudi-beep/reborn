from reborn.domain.memory_record import MemoryRecord


def format_memories_for_prompt(memories: list[MemoryRecord]) -> str:
    """
    Formats past MemoryRecords into a short block of prompt text.

    Shared by GoalEvaluator and Planner rather than duplicated in
    both — extracted here once a second consumer needed the identical
    logic, following the same "extract on the second real occurrence"
    principle already used elsewhere in this project (e.g. the test
    fixtures shared between GoalEvaluator's and Planner's own tests).

    Explicitly frames this as context, not authority: WorldState
    remains the source of truth for the current state of the desktop,
    per the rule already established on WorldState itself ("If Memory
    and WorldState disagree, WorldState wins"). This function exists
    to remind the model of that every time memory is included, not
    just to leave it implicit.
    """
    if not memories:
        return "No relevant past experience available."

    lines = [
        "Relevant past experience (context only — the current WorldState "
        "and screenshot below are the authoritative source of truth for "
        "what is true right now):"
    ]
    for record in memories:
        outcome = "succeeded" if record.completed else "failed"
        reason = f" — {record.reason}" if record.reason else ""
        lines.append(f'- Goal "{record.goal_objective}": {outcome}{reason}')
    return "\n".join(lines)
