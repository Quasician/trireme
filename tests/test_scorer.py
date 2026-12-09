"""The scorer against a tiny hand-written recording, with every number worked out by hand."""

import json

import pytest

from trireme.scorer import ReconciliationError, score_lines


def ev(t, type_, **fields):
    return json.dumps({"t": t, "type": type_, **fields}, sort_keys=True)


CONFIG = {"workload": {"run_hours": 1, "seed": 1}, "strategy": "optimistic", "strategy_params": {}}


def tiny_run():
    # One hour. Four changes submitted, three land, one is reverted after 20 minutes,
    # one is rejected for a conflict. Main is broken from 10:00 to 30:00.
    return [
        ev(0, "run_start", config=CONFIG),
        ev(0, "claim", agent=0, task="t1", attempt=0, base=0),
        ev(0, "claim", agent=1, task="t2", attempt=0, base=0),
        ev(300, "submit", agent=0, change="c1", task="t1"),
        ev(300, "land", change="c1", task="t1", seq=1, evidence="conflict_check", defective=False, broke_main=False, audit_flagged=False),
        ev(600, "submit", agent=1, change="c2", task="t2"),
        ev(600, "land", change="c2", task="t2", seq=2, evidence="conflict_check", defective=False, broke_main=True, audit_flagged=False),
        ev(600, "health", healthy=False, cause="land c2", broken_edges=1, defects=0),
        ev(600, "claim", agent=1, task="t3", attempt=0, base=2),
        ev(900, "test_end", test="x1", label="head", passed=False, subject=["c1", "c2"], base_broken=False, seconds=600),
        ev(1500, "test_end", test="x2", label="probe", passed=False, subject=["c2"], base_broken=False, seconds=600),
        ev(1800, "revert", change="c2", task="t2", seq=3, evidence=["x1", "x2"]),
        ev(1800, "health", healthy=True, cause="revert c2", broken_edges=0, defects=0),
        ev(1800, "claim", agent=0, task="t2", attempt=1, base=3),
        ev(2400, "submit", agent=1, change="c3", task="t3"),
        ev(2400, "land", change="c3", task="t3", seq=4, evidence="conflict_check", defective=False, broke_main=False, audit_flagged=False),
        ev(2700, "submit", agent=0, change="c4", task="t2"),
        ev(2700, "reject", change="c4", task="t2", reason="conflict", semantic=False),
        ev(3000, "test_end", test="x3", label="head", passed=True, subject=["c3"], base_broken=True, seconds=600),
        ev(3600, "run_end", healthy=True, main_seq=4, live_landings=2, reverts=1),
    ]


def test_tiny_run_scores_by_hand():
    s = score_lines(tiny_run())
    # Good: c1 and c3. c2 was reverted.
    assert s.good == 2 and s.landed == 3 and s.reverted == 1
    # c2 was on main from 600 to 1800: 20 minutes. Rate = 2 good / 60 min.
    # Penalty = 20 * 2/60 = 0.6667. Primary = (2 - 0.6667) / 1 hour.
    assert s.revert_penalty == pytest.approx(0.6667, abs=1e-4)
    assert s.good_per_hour == pytest.approx(1.3333, abs=1e-4)
    # Main broken from 600 to 1800 of 3600 seconds: healthy 2/3.
    assert s.main_health_share == pytest.approx(0.6667, abs=1e-4)
    assert s.time_to_recover_min == 20.0 and s.recoveries == 1
    # x1 covers c1 (good) and c2 (reverted): half its 10 minutes wasted. x2 covers only
    # c2: all 10 wasted. x3's base was broken: all 10 wasted. 25 of 30 minutes.
    assert s.test_minutes == 30
    assert s.wasted_ci_share == pytest.approx(0.8333, abs=1e-4)
    # 4 submitted: 1 conflict; c2 broke main without being defective, a semantic break.
    assert s.conflicts_per_100 == 25.0 and s.semantic_breakage_per_100 == 25.0
    # t2 was attempted by agents 1 and then 0, never at the same time: rework, not
    # duplication. Rework: 1 reject + 1 revert of 4 submitted.
    assert s.duplicated_per_100 == 0.0
    assert s.rework_per_100 == 50.0


def test_revert_of_a_change_that_never_landed_fails_reconciliation():
    lines = tiny_run()
    lines.insert(-1, ev(3500, "revert", change="ghost", task="t9", seq=5, evidence=["x1"]))
    with pytest.raises(ReconciliationError):
        score_lines(lines)


def test_reconciliation_against_engine_counts():
    lines = tiny_run()
    lines[-1] = ev(3600, "run_end", healthy=True, main_seq=4, live_landings=3, reverts=1)
    with pytest.raises(ReconciliationError):
        score_lines(lines)


def test_overlapping_breaks_are_charged_once_and_open_breakage_counts():
    # Two changes break main at 10 and 20 minutes; one revert at 40; main stays broken
    # until the end of the hour. Broken time is 50 minutes, counted once.
    lines = [
        ev(0, "run_start", config=CONFIG),
        ev(0, "claim", agent=0, task="t1", attempt=0, base=0),
        ev(0, "claim", agent=1, task="t2", attempt=0, base=0),
        ev(0, "claim", agent=2, task="t3", attempt=0, base=0),
        ev(300, "submit", agent=2, change="c0", task="t3"),
        ev(300, "land", change="c0", task="t3", seq=1, evidence="conflict_check", defective=False, broke_main=False, audit_flagged=False),
        ev(600, "submit", agent=0, change="c1", task="t1"),
        ev(600, "land", change="c1", task="t1", seq=2, evidence="conflict_check", defective=True, broke_main=True, audit_flagged=False),
        ev(600, "health", healthy=False, cause="land c1", broken_edges=0, defects=1),
        ev(1200, "submit", agent=1, change="c2", task="t2"),
        ev(1200, "land", change="c2", task="t2", seq=3, evidence="conflict_check", defective=True, broke_main=True, audit_flagged=False),
        ev(2400, "revert", change="c1", task="t1", seq=4, evidence=[]),
        ev(3600, "run_end", healthy=False, main_seq=4, live_landings=2, reverts=1),
    ]
    s = score_lines(lines)
    assert s.broken_minutes == 50.0
    assert s.main_health_share == pytest.approx(1 / 6, abs=1e-4)
    assert s.unrecovered_min == 50.0 and s.recoveries == 0
    assert s.time_to_recover_min == 50.0  # a lower bound: main never recovered
    # One good change (c0); primary = good per hour x health share.
    assert s.good_per_hour == pytest.approx(1 / 6, abs=1e-4)
