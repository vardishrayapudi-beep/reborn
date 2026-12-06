from datetime import datetime, timezone

import pytest

from reborn.domain.action import OpenAppAction, WaitAction
from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.domain.world_state import Screenshot, WorldState
from reborn.services.agent import Agent, MaxCyclesExceededError
from reborn.services.execution_error import ExecutionError
from reborn.services.goal_evaluator import GoalEvaluation, GoalEvaluationError
from reborn.services.planner import PlanningError


def make_world_state() -> WorldState:
    return WorldState(
        captured_at=datetime.now(timezone.utc),
        screenshot=Screenshot(image_bytes=b"x", width=10, height=10),
    )


class FakePerception:
    def __init__(self):
        self.call_count = 0

    def observe(self) -> WorldState:
        self.call_count += 1
        return make_world_state()


class FakeGoalEvaluator:
    """Returns/raises the next scripted response on each call."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def evaluate(self, goal, world_state, relevant_memories=None):
        self.calls.append((goal, world_state, relevant_memories))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakePlanner:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.failures_seen = []

    def plan(self, goal, world_state, relevant_memories=None, recent_failures=None):
        self.calls.append((goal, world_state, relevant_memories))
        self.failures_seen.append(list(recent_failures or []))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeExecutor:
    def __init__(self, raise_on_call: Exception | None = None):
        self.executed_actions = []
        self._raise_on_call = raise_on_call

    def execute(self, action):
        if self._raise_on_call is not None:
            raise self._raise_on_call
        self.executed_actions.append(action)


class FakeMemory:
    """Records what it's asked to retrieve/store; returns scripted retrieval results."""

    def __init__(self, retrieval_result=None):
        self._retrieval_result = retrieval_result or []
        self.retrieve_calls = []
        self.stored_records = []

    def retrieve_relevant(self, goal, limit=5):
        self.retrieve_calls.append((goal, limit))
        return self._retrieval_result

    def store(self, record):
        self.stored_records.append(record)


def test_agent_stops_immediately_when_goal_already_complete():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="already done")])
    planner = FakePlanner([])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor)
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.cycles_run == 1
    assert result.reason == "already done"
    assert perception.call_count == 1
    assert len(planner.calls) == 0  # never planned — nothing to do
    assert len(executor.executed_actions) == 0  # never executed


def test_agent_plans_and_executes_until_goal_is_complete():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False, reason="not yet"),
        GoalEvaluation(completed=False, reason="not yet"),
        GoalEvaluation(completed=True, reason="done"),
    ])
    action = WaitAction(seconds=1)
    planner = FakePlanner([action, action])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor)
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.cycles_run == 3
    assert perception.call_count == 3  # fresh WorldState every cycle
    assert len(planner.calls) == 2
    assert executor.executed_actions == [action, action]


def test_agent_raises_max_cycles_exceeded_when_goal_never_completes():
    perception = FakePerception()
    action = WaitAction(seconds=1)
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([action, action, action])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, max_cycles=3)

    with pytest.raises(MaxCyclesExceededError):
        agent.run(Goal(objective="Impossible goal"))


def test_agent_retries_evaluation_failure_then_succeeds():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([
        GoalEvaluationError("malformed response"),
        GoalEvaluation(completed=True, reason="recovered"),
    ])
    planner = FakePlanner([])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, max_evaluation_retries=3)
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.reason == "recovered"
    assert len(evaluator.calls) == 2


def test_agent_raises_after_evaluation_retries_exhausted():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluationError("bad response")] * 3)
    planner = FakePlanner([])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, max_evaluation_retries=3)

    with pytest.raises(GoalEvaluationError):
        agent.run(Goal(objective="Open Notepad"))

    assert len(evaluator.calls) == 3  # exactly the retry budget, no more


def test_agent_raises_planning_error_after_consecutive_failure_cap():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([PlanningError("unplannable")] * 3)
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor)  # default cap: 3

    with pytest.raises(PlanningError):
        agent.run(Goal(objective="Open Notepad"))

    assert len(planner.calls) == 3  # exactly the cap, no more


def test_agent_raises_execution_error_after_consecutive_failure_cap():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([WaitAction(seconds=1)] * 3)
    executor = FakeExecutor(raise_on_call=ExecutionError("click failed"))

    agent = Agent(perception, evaluator, planner, executor)

    with pytest.raises(ExecutionError):
        agent.run(Goal(objective="Open Notepad"))

    assert len(planner.calls) == 3


# --- Memory integration --------------------------------------------------

def test_agent_without_memory_behaves_exactly_as_before():
    """No memory configured (the default) means zero memory-related calls."""
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="done")])
    planner = FakePlanner([])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor)  # memory=None, the default
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.cycles_run == 1


def test_agent_retrieves_relevant_memories_once_at_start_of_run():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="done")])
    planner = FakePlanner([])
    executor = FakeExecutor()
    memory = FakeMemory()

    agent = Agent(perception, evaluator, planner, executor, memory=memory)
    goal = Goal(objective="Open Notepad")
    agent.run(goal)

    assert len(memory.retrieve_calls) == 1
    retrieved_goal, limit = memory.retrieve_calls[0]
    assert retrieved_goal is goal
    assert limit == 5  # default memory_retrieval_limit


def test_agent_passes_retrieved_memories_to_evaluator_and_planner():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False, reason="not yet"),
        GoalEvaluation(completed=True, reason="done"),
    ])
    planner = FakePlanner([WaitAction(seconds=1)])
    executor = FakeExecutor()
    past_record = MemoryRecord(
        goal_objective="Open Notepad",
        completed=True,
        reason="worked before",
        cycles_run=2,
        actions_taken=("OpenAppAction(app_name='notepad.exe')",),
        created_at=datetime.now(timezone.utc),
    )
    memory = FakeMemory(retrieval_result=[past_record])

    agent = Agent(perception, evaluator, planner, executor, memory=memory)
    agent.run(Goal(objective="Open Notepad"))

    _, _, memories_seen_by_evaluator = evaluator.calls[0]
    _, _, memories_seen_by_planner = planner.calls[0]
    assert memories_seen_by_evaluator == [past_record]
    assert memories_seen_by_planner == [past_record]


def test_agent_stores_success_record_on_completion():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="Notepad is open")])
    planner = FakePlanner([])
    executor = FakeExecutor()
    memory = FakeMemory()

    agent = Agent(perception, evaluator, planner, executor, memory=memory)
    agent.run(Goal(objective="Open Notepad"))

    assert len(memory.stored_records) == 1
    record = memory.stored_records[0]
    assert record.completed is True
    assert record.goal_objective == "Open Notepad"
    assert record.reason == "Notepad is open"
    assert record.cycles_run == 1


def test_agent_stores_failure_record_and_still_raises_on_planning_error():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([PlanningError("unplannable")] * 3)
    executor = FakeExecutor()
    memory = FakeMemory()

    agent = Agent(perception, evaluator, planner, executor, memory=memory)

    with pytest.raises(PlanningError):
        agent.run(Goal(objective="Open Notepad"))

    assert len(memory.stored_records) == 1
    record = memory.stored_records[0]
    assert record.completed is False
    assert "unplannable" in record.reason


def test_agent_stores_failure_record_on_max_cycles_exceeded():
    perception = FakePerception()
    action = WaitAction(seconds=1)
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 2)
    planner = FakePlanner([action, action])
    executor = FakeExecutor()
    memory = FakeMemory()

    agent = Agent(perception, evaluator, planner, executor, max_cycles=2, memory=memory)

    with pytest.raises(MaxCyclesExceededError):
        agent.run(Goal(objective="Impossible goal"))

    assert len(memory.stored_records) == 1
    assert memory.stored_records[0].completed is False
    assert memory.stored_records[0].cycles_run == 2


def test_agent_records_actions_taken_in_memory():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False, reason="not yet"),
        GoalEvaluation(completed=True, reason="done"),
    ])
    action = WaitAction(seconds=1)
    planner = FakePlanner([action])
    executor = FakeExecutor()
    memory = FakeMemory()

    agent = Agent(perception, evaluator, planner, executor, memory=memory)
    agent.run(Goal(objective="Open Notepad"))

    record = memory.stored_records[0]
    assert record.actions_taken == (repr(action),)


def test_agent_memory_write_failure_does_not_mask_successful_result():
    class BrokenMemory:
        def retrieve_relevant(self, goal, limit=5):
            return []

        def store(self, record):
            raise IOError("disk full")

    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="done")])
    planner = FakePlanner([])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, memory=BrokenMemory())
    result = agent.run(Goal(objective="Open Notepad"))  # must not raise

    assert result.cycles_run == 1


def test_agent_memory_write_failure_does_not_mask_original_exception():
    class BrokenMemory:
        def retrieve_relevant(self, goal, limit=5):
            return []

        def store(self, record):
            raise IOError("disk full")

    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([PlanningError("unplannable")] * 3)
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, memory=BrokenMemory())

    with pytest.raises(PlanningError):  # not IOError — original failure wins
        agent.run(Goal(objective="Open Notepad"))


# --- Step-failure recovery -----------------------------------------------

class FlakyExecutor:
    """Raises/executes according to a script, one entry per call."""

    def __init__(self, script):
        self._script = list(script)
        self.executed_actions = []

    def execute(self, action):
        outcome = self._script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        self.executed_actions.append(action)


def test_agent_recovers_from_planning_error_and_feeds_it_back_to_planner():
    action = WaitAction(seconds=1)
    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False),
        GoalEvaluation(completed=False),
        GoalEvaluation(completed=True, reason="done"),
    ])
    planner = FakePlanner([PlanningError("bad json"), action])
    executor = FakeExecutor()

    agent = Agent(FakePerception(), evaluator, planner, executor)
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.cycles_run == 3
    assert executor.executed_actions == [action]
    assert planner.failures_seen[0] == []
    assert any("bad json" in f for f in planner.failures_seen[1])


def test_agent_recovers_from_execution_error_and_tells_planner_what_failed():
    bad = OpenAppAction(app_name="cmd")
    good = OpenAppAction(app_name="notepad")
    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False),
        GoalEvaluation(completed=False),
        GoalEvaluation(completed=True, reason="done"),
    ])
    planner = FakePlanner([bad, good])
    executor = FlakyExecutor([ExecutionError("not on the allowlist"), None])

    agent = Agent(FakePerception(), evaluator, planner, executor)
    result = agent.run(Goal(objective="Open Notepad"))

    assert result.cycles_run == 3
    assert executor.executed_actions == [good]
    feedback = planner.failures_seen[1]
    assert len(feedback) == 1
    assert "cmd" in feedback[0] and "not on the allowlist" in feedback[0]


def test_failure_feedback_includes_underlying_cause():
    try:
        try:
            raise FileNotFoundError("no such file")
        except FileNotFoundError as cause:
            raise ExecutionError("Failed to execute x") from cause
    except ExecutionError as exc:
        error = exc

    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 2 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([WaitAction(seconds=1)] * 2)
    executor = FlakyExecutor([error, None])

    Agent(FakePerception(), evaluator, planner, executor).run(Goal(objective="g"))

    assert "FileNotFoundError" in planner.failures_seen[1][0]


def test_successful_step_resets_consecutive_failure_count():
    action = WaitAction(seconds=1)
    err = PlanningError("flaky")
    # fail, fail, ok, fail, fail, then complete: never 3 in a row, so no raise
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 5 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([err, err, action, err, err])
    executor = FakeExecutor()

    result = Agent(FakePerception(), evaluator, planner, executor).run(Goal(objective="g"))

    assert result.cycles_run == 6


def test_earlier_failures_stay_visible_to_planner_after_a_success():
    action = WaitAction(seconds=1)
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([PlanningError("first problem"), action, action])
    executor = FakeExecutor()

    Agent(FakePerception(), evaluator, planner, executor).run(Goal(objective="g"))

    # third plan() call happens after a success but still sees the old failure
    assert any("first problem" in f for f in planner.failures_seen[2])


def test_step_failures_still_count_toward_max_cycles():
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([PlanningError("x")] * 3)
    agent = Agent(
        FakePerception(), evaluator, planner, FakeExecutor(),
        max_cycles=3, max_consecutive_step_failures=10,
    )

    with pytest.raises(MaxCyclesExceededError):
        agent.run(Goal(objective="g"))


def test_failed_execution_is_recorded_in_memory_actions():
    action = WaitAction(seconds=1)
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 2 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([action, action])
    executor = FlakyExecutor([ExecutionError("boom"), None])
    memory = FakeMemory()

    Agent(FakePerception(), evaluator, planner, executor, memory=memory).run(Goal(objective="g"))

    assert memory.stored_records[0].actions_taken == (f"{action!r} [FAILED]", repr(action))


def test_long_failure_text_is_truncated():
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 2 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([PlanningError("x" * 5000), WaitAction(seconds=1)])

    Agent(FakePerception(), evaluator, planner, FakeExecutor()).run(Goal(objective="g"))

    assert len(planner.failures_seen[1][0]) <= 300


def test_failure_reason_stored_in_memory_is_truncated():
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([PlanningError("y" * 5000)])
    memory = FakeMemory()
    agent = Agent(
        FakePerception(), evaluator, planner, FakeExecutor(),
        memory=memory, max_consecutive_step_failures=1,
    )

    with pytest.raises(PlanningError):
        agent.run(Goal(objective="g"))

    assert len(memory.stored_records[0].reason) <= 300


# --- Backoff -------------------------------------------------------------

def test_evaluation_retries_back_off_exponentially_without_sleeping_after_last():
    sleeps = []
    evaluator = FakeGoalEvaluator([GoalEvaluationError("bad")] * 3)
    agent = Agent(
        FakePerception(), evaluator, FakePlanner([]), FakeExecutor(),
        max_evaluation_retries=3, retry_delay_seconds=1.0, sleep=sleeps.append,
    )

    with pytest.raises(GoalEvaluationError):
        agent.run(Goal(objective="g"))

    assert sleeps == [1.0, 2.0]


def test_step_failures_back_off_exponentially_and_not_before_raising():
    sleeps = []
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 3)
    planner = FakePlanner([PlanningError("x")] * 3)
    agent = Agent(
        FakePerception(), evaluator, planner, FakeExecutor(),
        retry_delay_seconds=0.5, sleep=sleeps.append,
    )

    with pytest.raises(PlanningError):
        agent.run(Goal(objective="g"))

    assert sleeps == [0.5, 1.0]


def test_no_sleep_when_retry_delay_is_zero():
    sleeps = []
    evaluator = FakeGoalEvaluator([GoalEvaluationError("bad"), GoalEvaluation(completed=True)])
    agent = Agent(
        FakePerception(), evaluator, FakePlanner([]), FakeExecutor(),
        retry_delay_seconds=0.0, sleep=sleeps.append,
    )

    agent.run(Goal(objective="g"))

    assert sleeps == []


# --- Constructor validation ----------------------------------------------

@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_cycles": 0},
        {"max_evaluation_retries": 0},
        {"max_consecutive_step_failures": 0},
        {"retry_delay_seconds": -1},
    ],
)
def test_agent_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        Agent(FakePerception(), FakeGoalEvaluator([]), FakePlanner([]), FakeExecutor(), **kwargs)


# --- Logging -------------------------------------------------------------

def test_agent_logs_step_failure_as_warning(caplog):
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)] * 2 + [GoalEvaluation(completed=True)])
    planner = FakePlanner([PlanningError("bad json"), WaitAction(seconds=1)])

    with caplog.at_level("INFO", logger="reborn.services.agent"):
        Agent(FakePerception(), evaluator, planner, FakeExecutor()).run(Goal(objective="g"))

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert any("bad json" in r.getMessage() for r in warnings)


def test_agent_logs_failed_run_as_error(caplog):
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([PlanningError("nope")])
    agent = Agent(
        FakePerception(), evaluator, planner, FakeExecutor(), max_consecutive_step_failures=1
    )

    with caplog.at_level("INFO", logger="reborn.services.agent"):
        with pytest.raises(PlanningError):
            agent.run(Goal(objective="g"))

    assert any(r.levelname == "ERROR" and "Run failed" in r.getMessage() for r in caplog.records)


def test_memory_write_failure_is_logged_not_silent(caplog):
    class BrokenMemory:
        def retrieve_relevant(self, goal, limit=5):
            return []

        def store(self, record):
            raise IOError("disk full")

    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=True, reason="done")])

    with caplog.at_level("ERROR", logger="reborn.services.agent"):
        Agent(
            FakePerception(), evaluator, FakePlanner([]), FakeExecutor(), memory=BrokenMemory()
        ).run(Goal(objective="g"))

    assert any("Failed to write memory" in r.getMessage() for r in caplog.records)


# --- Target acquisition + step recovery together --------------------------

def test_agent_acquires_target_first_and_still_recovers_from_a_failed_step():
    from reborn.domain.target import Target
    from reborn.services.strategy_engine import AcquisitionResult, AttemptRecord

    order = []

    class Resolver:
        def resolve(self, goal):
            order.append("resolve")
            return Target("Demo App")

    class Engine:
        def acquire(self, goal, target):
            order.append("acquire")
            return AcquisitionResult(
                acquired=True, reason="ok", strategy="launch_local",
                attempts=(AttemptRecord("launch_local", True, 1.0),),
            )

    class OrderedPlanner(FakePlanner):
        def plan(self, *args, **kwargs):
            order.append("plan")
            return super().plan(*args, **kwargs)

    evaluator = FakeGoalEvaluator([
        GoalEvaluation(completed=False), GoalEvaluation(completed=False),
        GoalEvaluation(completed=True, reason="done"),
    ])
    planner = OrderedPlanner([PlanningError("bad json"), WaitAction(seconds=1)])
    memory = FakeMemory()

    result = Agent(
        FakePerception(), evaluator, planner, FakeExecutor(), memory=memory,
        target_resolver=Resolver(), strategy_engine=Engine(),
    ).run(Goal(objective="Open Demo App"))

    assert order[:2] == ["resolve", "acquire"] and order.count("plan") == 2
    assert result.cycles_run == 3
    assert "strategy:launch_local:ok" in memory.stored_records[0].actions_taken
