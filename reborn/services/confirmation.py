from typing import Callable, Protocol

from reborn.domain.goal import Goal
from reborn.domain.strategy import Strategy


class ConfirmationGate(Protocol):
    """
    Asks a human whether an irreversible Strategy may run. Returning
    anything other than True means "do not run it".

    A Protocol, like ReasoningClient and MemoryStore, so a GUI prompt
    (the desktop companion) can replace the console one without touching
    StrategyEngine.
    """

    def confirm(self, strategy: Strategy, goal: Goal) -> bool:
        ...


class DenyAllGate:
    """Safe default: refuses every irreversible strategy."""

    def confirm(self, strategy: Strategy, goal: Goal) -> bool:
        return False


class ConsoleConfirmationGate:
    """
    Prints exactly what would run (the literal actions, so the human sees
    the real package id or command, not a summary) and waits for y/yes.
    End-of-input or anything else counts as no.
    """

    def __init__(
        self,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        self._input = input_fn
        self._output = output_fn

    def confirm(self, strategy: Strategy, goal: Goal) -> bool:
        self._output(f"REBORN wants to run an irreversible step for: {goal.objective}")
        self._output(f"Strategy: {strategy.name}")
        for action in strategy.actions:
            self._output(f"  - {action!r}")
        try:
            answer = self._input("Allow this? [y/N] ")
        except EOFError:
            return False
        return answer.strip().lower() in {"y", "yes"}
