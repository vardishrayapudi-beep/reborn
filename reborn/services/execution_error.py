class ExecutionError(Exception):
    """
    Raised when Executor cannot mechanically perform an Action — e.g.
    the automation call fails, or the target application cannot be
    launched.

    Distinct from whether the action achieved its intended effect on
    the Goal — Executor has no way to know that. Whether the action
    actually helped is discovered next cycle, when Perception observes
    a fresh WorldState and GoalEvaluator judges it. ExecutionError only
    means the action itself could not be carried out at all.

    Handling this failure (retry, abort, report) is the Agent's
    responsibility — same boundary as GoalEvaluationError and
    PlanningError.

    Lives in its own module, separate from Executor itself, so that
    code which only needs the exception type (e.g. Agent, or tests
    constructing a fake failure) doesn't transitively import
    pyautogui — which requires a real display and isn't installable
    in headless/CI environments.
    """
