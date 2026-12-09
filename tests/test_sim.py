import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from trireme.model import Change
from trireme.replay import verify
from trireme.scorer import score_lines
from trireme.sim import InvariantViolation, Simulation, run_simulation
from trireme.workload import RunConfig, WorkloadConfig

SRC = str(Path(__file__).resolve().parents[1] / "src")

SMALL = WorkloadConfig(overlap=0.4, test_minutes=10, agents=4, run_hours=3, seed=7)
STRATEGIES = [("batched", {"batch_size": 4}), ("optimistic", {}), ("optimistic", {"parallel_probes": 4})]


@pytest.mark.parametrize("name,params", STRATEGIES)
def test_replay_matches_byte_for_byte(name, params):
    lines = run_simulation(RunConfig(SMALL, name, params))
    result = verify(lines)
    assert result.identical, f"replay differs at line {result.first_difference}"
    assert result.scores_equal


@pytest.mark.parametrize("name,params", STRATEGIES)
def test_runs_are_identical_across_python_hash_seeds(name, params):
    """Catches iteration over unordered sets leaking into the event order."""
    code = (
        "import sys, json; sys.path.insert(0, sys.argv[1]);"
        "from trireme.sim import run_simulation;"
        "from trireme.workload import RunConfig, WorkloadConfig;"
        f"cfg = WorkloadConfig(**json.loads(sys.argv[2]));"
        f"print('\\n'.join(run_simulation(RunConfig(cfg, {name!r}, {params!r}))))"
    )
    from dataclasses import asdict

    outputs = []
    for hash_seed in ("0", "12345"):
        env = dict(os.environ, PYTHONHASHSEED=hash_seed)
        out = subprocess.run(
            [sys.executable, "-c", code, SRC, json.dumps(asdict(SMALL))],
            env=env, capture_output=True, text=True, check=True,
        ).stdout
        outputs.append(out)
    assert outputs[0] == outputs[1]


def test_batched_queue_never_breaks_main():
    lines = run_simulation(RunConfig(SMALL, "batched", {"batch_size": 4}))
    score = score_lines(lines)
    assert score.main_health_share == 1.0
    assert score.reverted == 0
    events = [json.loads(line) for line in lines]
    assert all(ev["evidence"] != "conflict_check" for ev in events if ev["type"] == "land")


@pytest.mark.parametrize("probes", [1, 4])
def test_optimistic_reverts_what_breaks_main(probes):
    cfg = WorkloadConfig(overlap=0.6, test_minutes=10, agents=6, run_hours=4, seed=3, defect_rate=0.15)
    lines = run_simulation(RunConfig(cfg, "optimistic", {"parallel_probes": probes}))
    assert verify(lines).identical
    events = [json.loads(line) for line in lines]
    reverts = [ev for ev in events if ev["type"] == "revert"]
    assert reverts, "expected at least one revert at a 15% defect rate"
    for ev in reverts:
        assert ev["evidence"], "every revert cites the failed tests that found it"


def test_every_landing_names_its_evidence():
    for name, params in STRATEGIES:
        events = [json.loads(line) for line in run_simulation(RunConfig(SMALL, name, params))]
        passed = {ev["test"]: ev for ev in events if ev["type"] == "test_end" and ev["passed"]}
        for ev in (e for e in events if e["type"] == "land"):
            if ev["evidence"] != "conflict_check":
                assert ev["change"] in passed[ev["evidence"]]["subject"]


def test_virtual_time_never_goes_backwards():
    for name, params in STRATEGIES:
        times = [json.loads(line)["t"] for line in run_simulation(RunConfig(SMALL, name, params))]
        assert times == sorted(times)


def test_engine_rejects_landing_with_a_textual_conflict():
    sim = Simulation(RunConfig(SMALL, "batched", {"batch_size": 4}))
    target = sorted(sim.main.state().versions)[0]
    first = Change(id="z1", task_id="tz1", agent=0, base=0, writes=(target,))
    second = Change(id="z2", task_id="tz2", agent=1, base=0, writes=(target,))
    from trireme.workload import Task

    for c in (first, second):
        sim.tasks[c.task_id] = Task(c.task_id, "modify", target)
        sim.pending[c.id] = (c, sim.tasks[c.task_id])
    sim.land(first, evidence="conflict_check")
    with pytest.raises(InvariantViolation):
        sim.land(second, evidence="conflict_check")


def test_engine_rejects_landing_without_a_passed_test():
    sim = Simulation(RunConfig(SMALL, "batched", {"batch_size": 4}))
    target = sorted(sim.main.state().versions)[0]
    c = Change(id="z1", task_id="tz1", agent=0, base=0, writes=(target,))
    from trireme.workload import Task

    sim.tasks[c.task_id] = Task(c.task_id, "modify", target)
    sim.pending[c.id] = (c, sim.tasks[c.task_id])
    with pytest.raises(InvariantViolation):
        sim.land(c, evidence="x99999")


class _NeverTests:
    """Lands everything after a conflict check and never tests or reverts anything."""

    name = "never_tests"

    def attach(self, engine):
        self.engine = engine

    def on_submit(self, change):
        if self.engine.main.state().conflicts(change):
            self.engine.reject(change, "conflict")
        else:
            self.engine.land(change, evidence="conflict_check")

    def on_test_result(self, test_id, passed):
        raise AssertionError("never requests tests")


def test_a_strategy_that_never_tests_cannot_beat_the_baseline(monkeypatch):
    """Regression for the M1 review: breakage that is never reverted must cost something."""
    from trireme import strategies

    monkeypatch.setitem(strategies.STRATEGIES, "never_tests", _NeverTests)
    cell = WorkloadConfig()  # the pilot cell
    reckless, baseline = [], []
    for seed in range(1, 6):
        c = WorkloadConfig(seed=seed)
        reckless.append(score_lines(run_simulation(RunConfig(c, "never_tests", {}))).good_per_hour)
        baseline.append(score_lines(run_simulation(RunConfig(c, "batched", {"batch_size": 4}))).good_per_hour)
    assert sum(reckless) < sum(baseline)


def test_verify_reports_a_diverged_recording_instead_of_crashing():
    lines = run_simulation(RunConfig(SMALL, "batched", {"batch_size": 4}))
    tampered = [line for line in lines if '"type":"work"' not in line or '"agent":0' not in line]
    result = verify(tampered)
    assert not result.identical and result.error
