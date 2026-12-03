from collections.abc import Callable, Sequence

from reborn.domain.goal import Goal


def parse_goal(
    argv: Sequence[str],
    prompt: Callable[[str], str] = input,
) -> Goal:
    """
    Builds a Goal from command-line arguments, e.g.

        python main.py Open Notepad
        python main.py "Open Notepad"

    Both forms work: all arguments are joined with spaces. With no
    arguments, asks interactively. Raises ValueError if the resulting
    objective is empty (Goal itself enforces that).

    Lives outside main.py so it can be tested on any OS - main.py imports
    Windows-only modules.
    """
    text = " ".join(argv).strip()
    if not text:
        text = prompt("What should REBORN do? ").strip()
    return Goal(objective=text)
