from datetime import datetime, timezone

import pytest

from reborn.domain.action import (
    FocusWindowAction,
    InstallAppAction,
    OpenAppAction,
    OpenUrlAction,
)
from reborn.domain.goal import Goal
from reborn.domain.target import Target
from reborn.domain.world_state import ActiveWindow, Screenshot, WorldState
from reborn.services.agent import Agent
from reborn.services.execution_error import ExecutionError
from reborn.services.goal_evaluator import GoalEvaluation
from reborn.services.json_memory_store import JsonMemoryStore
from reborn.services.memory import Memory
from reborn.services.strategy_catalog import DEFAULT_CONDITIONS
from reborn.services.strategy_engine import StrategyEngine, TargetUnavailableError
from reborn.services.strategy_selector import StrategySelector
from reborn.services.strategy_simulator import SimulationConfig
from reborn.services.strategy_stats import StrategyOutcomeStore

GOAL = Goal(objective="Open Demo App")
FULL = Target("Demo App", web_url="https://demo.example/app", winget_id="Publisher.Package")
NO_INSTALL = Target("Demo App", web_url="https://demo.example/app")
LOCAL_ONLY = Target("Demo App")
DEMO_WINDOW = ActiveWindow(title="Demo App", process_name="demo.exe")


class FakeDesktop:
    def __init__(self, active=None):
        self.active = active


class FakeExecutor:
    """Runs a per-action-type behaviour: raise ExecutionError, change the
    desktop, or do nothing (an action that 'worked' but had no visible effect)."""

    def __init__(self, desktop, behaviours=None):
        self.desktop, self.behaviours, self.executed = desktop, behaviours or {}, []

    def execute(self, action):
        self.executed.append(action)
        handler = self.behaviours.get(type(action))
        if handler:
            handler(self.desktop)


class FakePerception:
    def __init__(self, desktop):
        self.desktop, self.observations = desktop, 0

    def observe(self):
        self.observations += 1
        return WorldState(captured_at=datetime.now(timezone.utc),
                          screenshot=Screenshot(b"", 1, 1), active_window=self.desktop.active)


def fail(_desktop):
    raise ExecutionError("not found")


def show_demo(desktop):
    desktop.active = DEMO_WINDOW


class Gate:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def confirm(self, strategy, goal):
        self.asked.append(strategy.name)
        return self.answer


def make_engine(desktop, behaviours, tmp_path, gate=None):
    perception, executor = FakePerception(desktop), FakeExecutor(desktop, behaviours)
    store = StrategyOutcomeStore(tmp_path / "outcomes.jsonl")
    selector = StrategySelector(DEFAULT_CONDITIONS, SimulationConfig(trials=800, seed=1))
    clock = iter(range(0, 1000, 2)).__next__  # each attempt appears to take 2 s
    engine = StrategyEngine(perception, executor, selector, outcome_store=store,
                            confirmation_gate=gate, clock=lambda: float(clock()))
    return engine, executor, store


# --- engine ----------------------------------------------------------------


def test_target_already_in_front_needs_no_action(tmp_path):
    engine, executor, store = make_engine(FakeDesktop(DEMO_WINDOW), {}, tmp_path)
    result = engine.acquire(GOAL, FULL)
    assert result.acquired and result.attempts == () and executor.executed == []
    assert store.load_all() == []


def test_falls_through_failed_local_routes_to_the_web_version(tmp_path):
    behaviours = {FocusWindowAction: fail, OpenAppAction: fail, OpenUrlAction: show_demo}
    engine, executor, store = make_engine(FakeDesktop(), behaviours, tmp_path)
    result = engine.acquire(GOAL, NO_INSTALL)

    assert result.acquired and result.strategy == "web_equivalent"
    assert [a.succeeded for a in result.attempts][-1] is True
    assert all(not a.succeeded for a in result.attempts[:-1])
    assert any(isinstance(a, OpenUrlAction) for a in executor.executed)
    logged = store.load_all()  # every attempt, good or bad, is learned from
    assert len(logged) == len(result.attempts)
    assert logged[-1].succeeded and not logged[0].succeeded


def test_success_is_judged_by_a_fresh_observation_not_by_absence_of_errors(tmp_path):
    engine, _, _ = make_engine(FakeDesktop(), {}, tmp_path)  # every action 'works', nothing appears
    result = engine.acquire(GOAL, LOCAL_ONLY)
    assert not result.acquired
    assert all("did not appear" in a.detail for a in result.attempts)


def test_irreversible_install_never_runs_without_a_gate(tmp_path):
    engine, executor, _ = make_engine(FakeDesktop(), {FocusWindowAction: fail, OpenAppAction: fail,
                                                     OpenUrlAction: fail}, tmp_path, gate=None)
    result = engine.acquire(GOAL, FULL)
    assert not result.acquired
    assert not any(isinstance(a, InstallAppAction) for a in executor.executed)
    assert "Could not get 'Demo App' open" in result.reason and "Tried:" in result.reason


def test_install_runs_when_the_human_approves(tmp_path):
    installed = {"yes": False}

    def do_install(_d):
        installed["yes"] = True

    def launch(desktop):
        if not installed["yes"]:
            raise ExecutionError("not installed")
        desktop.active = DEMO_WINDOW

    gate = Gate(True)
    engine, executor, _ = make_engine(
        FakeDesktop(), {FocusWindowAction: fail, OpenAppAction: launch,
                        InstallAppAction: do_install, OpenUrlAction: fail}, tmp_path, gate)
    result = engine.acquire(GOAL, FULL)
    assert result.acquired and result.strategy == "install"
    assert gate.asked == ["install"]
    assert any(isinstance(a, InstallAppAction) for a in executor.executed)


def test_install_is_skipped_and_not_asked_twice_when_the_human_declines(tmp_path):
    gate = Gate(False)
    engine, executor, _ = make_engine(
        FakeDesktop(), {FocusWindowAction: fail, OpenAppAction: fail, OpenUrlAction: fail},
        tmp_path, gate)
    result = engine.acquire(GOAL, FULL)
    assert not result.acquired
    assert gate.asked == ["install"]
    assert not any(isinstance(a, InstallAppAction) for a in executor.executed)


def test_selector_is_only_offered_irreversible_routes_when_a_gate_exists(tmp_path):
    seen = []

    class SpySelector(StrategySelector):
        def choose(self, strategies, **kwargs):
            seen.append(kwargs["allow_irreversible"])
            return super().choose(strategies, **kwargs)

    for gate, expected in ((None, False), (Gate(False), True)):
        seen.clear()
        perception = FakePerception(FakeDesktop())
        executor = FakeExecutor(perception.desktop, {FocusWindowAction: fail, OpenAppAction: fail,
                                                     OpenUrlAction: fail})
        selector = SpySelector(DEFAULT_CONDITIONS, SimulationConfig(trials=500, seed=1))
        StrategyEngine(perception, executor, selector, confirmation_gate=gate).acquire(GOAL, FULL)
        assert seen and set(seen) == {expected}


def test_loop_always_terminates_even_if_every_route_fails(tmp_path):
    engine, _, _ = make_engine(FakeDesktop(), {FocusWindowAction: fail, OpenAppAction: fail,
                                              OpenUrlAction: fail, InstallAppAction: fail},
                               tmp_path, Gate(True))
    result = engine.acquire(GOAL, FULL)
    assert not result.acquired and len(result.attempts) <= 4


def test_outcome_store_failure_does_not_change_the_result(tmp_path):
    class BrokenStore:
        def append(self, _):
            raise OSError("disk full")

    perception = FakePerception(FakeDesktop())
    executor = FakeExecutor(perception.desktop, {OpenAppAction: show_demo})
    engine = StrategyEngine(perception, executor,
                            StrategySelector(DEFAULT_CONDITIONS, SimulationConfig(trials=500, seed=1)),
                            outcome_store=BrokenStore())
    assert engine.acquire(GOAL, LOCAL_ONLY).acquired


# --- agent integration -----------------------------------------------------


class FakeResolver:
    def __init__(self, target):
        self.target, self.calls = target, 0

    def resolve(self, goal):
        self.calls += 1
        return self.target


class FakeEvaluator:
    """Complete exactly when the demo window is in front."""

    def evaluate(self, goal, world_state, memories):
        done = world_state.active_window is not None
        return GoalEvaluation(completed=done, reason="demo window visible" if done else "not yet")


class ExplodingPlanner:
    def plan(self, *args, **kwargs):
        raise AssertionError("planner should not be needed once the target is open")


def make_agent(desktop, behaviours, tmp_path, resolver, gate=None):
    engine, executor, _ = make_engine(desktop, behaviours, tmp_path, gate)
    memory = Memory(JsonMemoryStore(tmp_path / "memory.jsonl"))
    agent = Agent(perception=engine._perception, goal_evaluator=FakeEvaluator(),
                  planner=ExplodingPlanner(), executor=executor, max_cycles=3,
                  memory=memory, target_resolver=resolver, strategy_engine=engine)
    return agent, memory, executor


def test_agent_acquires_the_target_then_finishes_and_remembers_the_route(tmp_path):
    agent, memory, _ = make_agent(FakeDesktop(), {FocusWindowAction: fail, OpenAppAction: show_demo},
                                  tmp_path, FakeResolver(LOCAL_ONLY))
    result = agent.run(GOAL)
    assert result.cycles_run == 1
    record = memory.retrieve_relevant(GOAL)[0]
    assert record.completed
    assert any(a.startswith("strategy:launch_local:ok") for a in record.actions_taken)


def test_agent_raises_and_remembers_the_failure_when_the_target_cannot_be_opened(tmp_path):
    agent, memory, _ = make_agent(FakeDesktop(), {}, tmp_path, FakeResolver(LOCAL_ONLY))
    with pytest.raises(TargetUnavailableError, match="Demo App"):
        agent.run(GOAL)
    record = memory.retrieve_relevant(GOAL)[0]
    assert not record.completed and "Could not get 'Demo App' open" in record.reason
    assert record.cycles_run == 0


def test_goal_with_no_target_runs_exactly_as_before(tmp_path):
    desktop = FakeDesktop(DEMO_WINDOW)
    resolver = FakeResolver(None)
    agent, _, executor = make_agent(desktop, {}, tmp_path, resolver)
    assert agent.run(GOAL).cycles_run == 1
    assert resolver.calls == 1 and executor.executed == []


def test_agent_works_unchanged_without_the_strategy_layer(tmp_path):
    desktop = FakeDesktop(DEMO_WINDOW)
    agent = Agent(perception=FakePerception(desktop), goal_evaluator=FakeEvaluator(),
                  planner=ExplodingPlanner(), executor=FakeExecutor(desktop))
    assert agent.run(GOAL).cycles_run == 1


def test_agent_constructor_guards():
    with pytest.raises(ValueError, match="together"):
        Agent(None, None, None, None, target_resolver=FakeResolver(None))
    with pytest.raises(ValueError, match="at least 1"):
        Agent(None, None, None, None, max_evaluation_retries=0)


def test_install_is_never_offered_or_asked_about_when_the_app_could_not_be_launched_afterwards(tmp_path):
    from reborn.services.strategy_catalog import StrategyCatalog

    gate = Gate(True)
    perception = FakePerception(FakeDesktop())
    executor = FakeExecutor(perception.desktop, {FocusWindowAction: fail, OpenUrlAction: fail})
    engine = StrategyEngine(
        perception, executor,
        StrategySelector(DEFAULT_CONDITIONS, SimulationConfig(trials=500, seed=1)),
        catalog_provider=lambda: StrategyCatalog(can_launch=lambda name: False),
        confirmation_gate=gate,
    )
    result = engine.acquire(GOAL, FULL)
    assert not result.acquired
    assert gate.asked == []  # the human is not even asked
    assert not any(isinstance(a, (InstallAppAction, OpenAppAction)) for a in executor.executed)
    assert {a.strategy for a in result.attempts} <= {"reuse_open", "web_equivalent"}


def test_outcome_store_failure_is_logged_not_silent(tmp_path, caplog):
    class BrokenStore:
        def append(self, _):
            raise OSError("disk full")

    perception = FakePerception(FakeDesktop())
    executor = FakeExecutor(perception.desktop, {OpenAppAction: show_demo})
    engine = StrategyEngine(perception, executor,
                            StrategySelector(DEFAULT_CONDITIONS, SimulationConfig(trials=500, seed=1)),
                            outcome_store=BrokenStore())
    with caplog.at_level("WARNING", logger="reborn.services.strategy_engine"):
        assert engine.acquire(GOAL, LOCAL_ONLY).acquired
    assert any("Could not record" in r.getMessage() for r in caplog.records)
