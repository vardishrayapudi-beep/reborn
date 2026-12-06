from datetime import datetime, timezone

import pytest

from reborn.domain.action import (
    FocusWindowAction,
    InstallAppAction,
    OpenAppAction,
    OpenUrlAction,
)
from reborn.domain.strategy import StrategyKind, StrategyOutcome
from reborn.domain.target import Target
from reborn.services.strategy_catalog import DEFAULT_PRIORS, StrategyCatalog
from reborn.services.strategy_stats import StrategyOutcomeStore, StrategyStats


def outcome(kind=StrategyKind.LAUNCH_LOCAL, app="Demo", ok=True, secs=2.0):
    return StrategyOutcome(kind, app, ok, secs, datetime.now(timezone.utc))


# --- stats -----------------------------------------------------------------


def test_without_history_estimates_equal_the_prior():
    assert StrategyStats().estimate(StrategyKind.WEB_EQUIVALENT, "Demo", 0.8, 10.0) == (0.8, 10.0)


def test_shrinkage_arithmetic_matches_the_documented_formula():
    stats = StrategyStats([outcome(ok=True)] * 4, prior_strength=4.0)
    p, _ = stats.estimate(StrategyKind.LAUNCH_LOCAL, "Demo", prior_p=0.5, prior_seconds=2.0)
    # kind level: (4 + 4*0.5) / 8 = 0.75 ; app level: (4 + 4*0.75) / 8 = 0.875
    assert p == pytest.approx(0.875)


def test_one_failure_lowers_the_estimate_but_never_bans_a_route():
    stats = StrategyStats([outcome(ok=False)], prior_strength=4.0)
    p, _ = stats.estimate(StrategyKind.LAUNCH_LOCAL, "Demo", prior_p=0.8, prior_seconds=2.0)
    assert 0.3 < p < 0.8


def test_history_for_one_app_only_partly_transfers_to_another():
    stats = StrategyStats([outcome(app="A", ok=False)] * 10)
    p_a, _ = stats.estimate(StrategyKind.LAUNCH_LOCAL, "A", 0.8, 2.0)
    p_b, _ = stats.estimate(StrategyKind.LAUNCH_LOCAL, "B", 0.8, 2.0)
    assert p_a < p_b < 0.8


def test_app_names_are_matched_case_insensitively():
    stats = StrategyStats([outcome(app="Demo", ok=False)] * 5)
    assert stats.estimate(StrategyKind.LAUNCH_LOCAL, "DEMO", 0.8, 2.0) == stats.estimate(
        StrategyKind.LAUNCH_LOCAL, "demo", 0.8, 2.0
    )


def test_durations_are_learned_too():
    stats = StrategyStats([outcome(secs=20.0)] * 30)
    _, secs = stats.estimate(StrategyKind.LAUNCH_LOCAL, "Demo", 0.8, prior_seconds=2.0)
    assert secs > 10.0


def test_prior_strength_must_be_positive():
    with pytest.raises(ValueError):
        StrategyStats(prior_strength=0)


# --- outcome store ---------------------------------------------------------


def test_store_round_trips_and_survives_a_corrupt_line(tmp_path):
    path = tmp_path / "sub" / "outcomes.jsonl"
    store = StrategyOutcomeStore(path)
    assert store.load_all() == []
    store.append(outcome(ok=True, secs=3.5))
    with path.open("a", encoding="utf-8") as f:
        f.write("{not json}\n")
        f.write('{"kind": "nonsense"}\n')
    store.append(outcome(kind=StrategyKind.INSTALL, ok=False))
    loaded = store.load_all()
    assert [o.kind for o in loaded] == [StrategyKind.LAUNCH_LOCAL, StrategyKind.INSTALL]
    assert loaded[0].seconds == 3.5 and loaded[1].succeeded is False


# --- catalog ---------------------------------------------------------------


def test_catalog_offers_only_routes_the_target_supports():
    names = lambda t: {s.name for s in StrategyCatalog().build(t)}
    assert names(Target("Plain")) == {"reuse_open", "launch_local"}
    assert names(Target("Web", web_url="https://example.com")) == {
        "reuse_open", "launch_local", "web_equivalent"}
    assert names(Target("All", web_url="https://example.com", winget_id="A.B")) == {
        "reuse_open", "launch_local", "web_equivalent", "install"}


def test_catalog_builds_the_expected_concrete_actions():
    target = Target("Demo App", web_url="https://example.com/app",
                    winget_id="Publisher.Package", window_hint="Demo")
    by_name = {s.name: s for s in StrategyCatalog().build(target)}
    assert by_name["reuse_open"].actions[0] == FocusWindowAction("Demo")
    assert by_name["launch_local"].actions == (OpenAppAction("Demo App"),)
    assert by_name["web_equivalent"].actions[0] == OpenUrlAction("https://example.com/app")
    assert by_name["install"].actions == (
        InstallAppAction("Publisher.Package"), OpenAppAction("Demo App"))


def test_only_install_is_irreversible():
    target = Target("All", web_url="https://example.com", winget_id="A.B")
    flags = {s.name: s.irreversible for s in StrategyCatalog().build(target)}
    assert flags == {"reuse_open": False, "launch_local": False,
                     "web_equivalent": False, "install": True}


def test_empty_history_leaves_conditional_priors_unchanged():
    """Marginal->conditional conversion must round-trip, or conditions would be counted twice."""
    target = Target("All", web_url="https://example.com", winget_id="A.B")
    plain = {s.name: s for s in StrategyCatalog().build(target)}
    learned = {s.name: s for s in StrategyCatalog(stats=StrategyStats()).build(target)}
    for name, s in plain.items():
        assert learned[name].p_success == pytest.approx(s.p_success)
        assert learned[name].mean_seconds == pytest.approx(s.mean_seconds)
    assert plain["launch_local"].p_success == DEFAULT_PRIORS[StrategyKind.LAUNCH_LOCAL].p_success


def test_repeated_failures_lower_a_routes_estimate_in_the_catalog():
    target = Target("Demo")
    history = [outcome(kind=StrategyKind.LAUNCH_LOCAL, app="Demo", ok=False)] * 12
    before = {s.name: s for s in StrategyCatalog().build(target)}["launch_local"]
    after = {s.name: s for s in StrategyCatalog(stats=StrategyStats(history)).build(target)}["launch_local"]
    assert after.p_success < before.p_success - 0.3
    assert after.p_success >= 0.02  # never exactly zero


def test_catalog_offers_no_launch_or_install_route_for_an_app_that_cannot_be_launched():
    target = Target("Mystery", web_url="https://example.com", winget_id="Pub.Mystery")
    names = {s.name for s in StrategyCatalog(can_launch=lambda name: False).build(target)}
    assert names == {"reuse_open", "web_equivalent"}  # no launch, and no install it could not follow


def test_catalog_keeps_every_route_for_a_launchable_app_and_when_no_check_is_given():
    target = Target("Demo App", web_url="https://example.com", winget_id="A.B")
    everything = {"reuse_open", "launch_local", "web_equivalent", "install"}
    assert {s.name for s in StrategyCatalog(can_launch=lambda name: True).build(target)} == everything
    assert {s.name for s in StrategyCatalog().build(target)} == everything


def test_can_launch_receives_the_apps_name():
    seen = []
    StrategyCatalog(can_launch=lambda name: seen.append(name) or True).build(Target("Demo App"))
    assert seen == ["Demo App"]


def test_corrupt_outcome_lines_are_logged_not_silent(tmp_path, caplog):
    path = tmp_path / "outcomes.jsonl"
    path.write_text("{not json}\n", encoding="utf-8")
    with caplog.at_level("WARNING", logger="reborn.services.strategy_stats"):
        assert StrategyOutcomeStore(path).load_all() == []
    assert any("line 1" in r.getMessage() for r in caplog.records)
