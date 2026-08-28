from datetime import datetime, timezone

import pytest

from reborn.domain.action import WaitAction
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

    def plan(self, goal, world_state, relevant_memories=None):
        self.calls.append((goal, world_state, relevant_memories))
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


def test_agent_propagates_planning_error_without_retry():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([PlanningError("unplannable")])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor)

    with pytest.raises(PlanningError):
        agent.run(Goal(objective="Open Notepad"))

    assert len(planner.calls) == 1  # no retry attempted


def test_agent_propagates_execution_error_without_retry():
    perception = FakePerception()
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([WaitAction(seconds=1)])
    executor = FakeExecutor(raise_on_call=ExecutionError("click failed"))

    agent = Agent(perception, evaluator, planner, executor)

    with pytest.raises(ExecutionError):
        agent.run(Goal(objective="Open Notepad"))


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
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([PlanningError("unplannable")])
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
    evaluator = FakeGoalEvaluator([GoalEvaluation(completed=False)])
    planner = FakePlanner([PlanningError("unplannable")])
    executor = FakeExecutor()

    agent = Agent(perception, evaluator, planner, executor, memory=BrokenMemory())

    with pytest.raises(PlanningError):  # not IOError — original failure wins
        agent.run(Goal(objective="Open Notepad"))
