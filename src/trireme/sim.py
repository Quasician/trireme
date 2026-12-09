"""The simulation engine: virtual clock, agents, CI simulator, and the landing engine.

Strategies talk to the engine only through the methods in the "Strategy interface"
section below. The engine owns main, the clock, CI machines and the recording, and it
checks the invariants listed in design doc section 17 as the run goes.
"""

from __future__ import annotations

import heapq
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .agents import AgentPolicy, ScriptedPolicy
from .model import Change, Main, RepoState
from .workload import RunConfig, Task, TaskGenerator, initial_repo


class InvariantViolation(RuntimeError):
    pass


def dumps(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


class EventQueue:
    """Events ordered by virtual time; ties break in insertion order."""

    def __init__(self) -> None:
        self._heap: list[tuple[int, int, tuple]] = []
        self._counter = 0
        self.last = 0

    def push(self, t: int, event: tuple) -> None:
        self._counter += 1
        heapq.heappush(self._heap, (t, self._counter, event))

    def pop(self) -> tuple[int, tuple]:
        t, _, event = heapq.heappop(self._heap)
        if t < self.last:
            raise InvariantViolation(f"virtual time went backwards: {t} < {self.last}")
        self.last = t
        return t, event

    def __bool__(self) -> bool:
        return bool(self._heap)


@dataclass
class Test:
    id: str
    label: str
    subject: list[str]
    base_broken: bool
    state: RepoState
    passed: bool | None = None
    started_at: int | None = None
    cancelled: bool = False


@dataclass
class Simulation:
    run_config: RunConfig
    policy: AgentPolicy | None = None
    lines: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        from .strategies import make_strategy

        self.run_config = resolve_params(self.run_config)
        self.cfg = self.run_config.workload
        self.horizon = self.cfg.run_hours * 3600
        self.test_seconds = self.cfg.test_minutes * 60
        self.now = 0
        self.events = EventQueue()
        self.main = Main(initial_repo(self.cfg))
        self.generator = TaskGenerator(self.cfg)
        self.requeued: deque[Task] = deque()
        self.attempts: dict[str, int] = {}
        if self.policy is None:
            self.policy = ScriptedPolicy(self.cfg)
        self.strategy = make_strategy(self.run_config.strategy, self.run_config.strategy_params)
        self.ci_free = self.cfg.ci_machines
        self.ci_waiting: deque[Test] = deque()
        self.tests: dict[str, Test] = {}
        self.pending: dict[str, tuple[Change, Task]] = {}  # submitted, not yet landed or rejected
        self.tasks: dict[str, Task] = {}
        self.change_count = 0
        self.test_count = 0
        self.healthy = True
        self.done = False
        self.waiting_agents: set[int] = set()  # at their cap of changes waiting to land

    # ------------------------------------------------------------------ recording

    def emit(self, type_: str, **fields: Any) -> None:
        self.lines.append(dumps({"t": self.now, "type": type_, **fields}))

    # ------------------------------------------------------------------ main loop

    def run(self) -> list[str]:
        if self.done:
            raise RuntimeError("a simulation runs once")
        self.emit("run_start", config=self.run_config.to_json())
        self.strategy.attach(self)
        for agent in range(self.cfg.agents):
            self._claim(agent)
        while self.events:
            t, event = self.events.pop()
            if t >= self.horizon:
                break
            self.now = t
            kind = event[0]
            if kind == "agent_done":
                self._agent_done(event[1], event[2])
            elif kind == "ci_done":
                self._ci_done(event[1])
            else:
                raise AssertionError(kind)
        self.now = self.horizon
        live = len(self.main.landings_between(0, self.main.seq))
        self.emit("run_end", healthy=self.healthy, main_seq=self.main.seq,
                  live_landings=live, reverts=len(self.main._reverted))
        self.done = True
        return self.lines

    def _claim(self, agent: int) -> None:
        if self.requeued:
            task = self.requeued.popleft()
        else:
            task = self.generator.next()
            self.tasks[task.id] = task
            self.emit("task", task=task.to_json())
        attempt = self.attempts.get(task.id, 0)
        self.attempts[task.id] = attempt + 1
        self.change_count += 1
        change_id = f"c{self.change_count:05d}"
        base = self.main.snapshot()
        self.emit("claim", agent=agent, task=task.id, attempt=attempt, base=base.seq)
        assert self.policy is not None
        seconds, change = self.policy.produce(agent, task, attempt, base, change_id)
        self.emit("work", agent=agent, seconds=seconds, change=change.to_json())
        self.events.push(self.now + seconds, ("agent_done", agent, change))

    def _agent_done(self, agent: int, change: Change) -> None:
        task = self.tasks[change.task_id]
        self.pending[change.id] = (change, task)
        self.emit("submit", agent=agent, change=change.id, task=task.id)
        self.strategy.on_submit(change)
        if self._can_start(agent):
            self._claim(agent)
        else:
            self.waiting_agents.add(agent)
            self.emit("agent_wait", agent=agent)

    def _pending_for(self, agent: int) -> int:
        return sum(1 for change, _ in self.pending.values() if change.agent == agent)

    def _can_start(self, agent: int) -> bool:
        cap = self.cfg.max_pending_per_agent
        return cap <= 0 or self._pending_for(agent) < cap

    def _release(self, change: Change) -> None:
        """A change left the queue (landed or rejected): its agent may start again."""
        agent = change.agent
        if agent in self.waiting_agents and self._can_start(agent):
            self.waiting_agents.discard(agent)
            self.emit("agent_resume", agent=agent)
            self._claim(agent)

    # ------------------------------------------------------------------ CI simulator

    def _start_test(self, test: Test) -> None:
        self.ci_free -= 1
        test.started_at = self.now
        self.emit("test_start", test=test.id)
        self.events.push(self.now + self.test_seconds, ("ci_done", test.id))

    def _ci_done(self, test_id: str) -> None:
        test = self.tests[test_id]
        if test.cancelled:
            return  # its machine was freed when it was cancelled
        test.passed = test.state.healthy()
        self.emit("test_end", test=test.id, label=test.label, passed=test.passed,
                  subject=test.subject, base_broken=test.base_broken, seconds=self.test_seconds)
        self.ci_free += 1
        if self.ci_waiting:
            self._start_test(self.ci_waiting.popleft())
        self.strategy.on_test_result(test.id, test.passed)

    # ------------------------------------------------------------------ health tracking

    def _update_health(self, cause: str) -> None:
        healthy = self.main.state().healthy()
        if healthy != self.healthy:
            self.healthy = healthy
            self.emit("health", healthy=healthy, cause=cause,
                      broken_edges=len(self.main.state().broken_edges()),
                      defects=len(self.main.state().defects))

    def _requeue(self, change: Change) -> None:
        self.pending.pop(change.id, None)
        self.requeued.append(self.tasks[change.task_id])
        self._release(change)

    # ------------------------------------------------------------------ Strategy interface

    def request_test(self, base: RepoState, state: RepoState, subject: list[str], label: str) -> str:
        """Ask CI to test `state`. `base` is the state the subject changes sit on."""
        self.test_count += 1
        test = Test(id=f"x{self.test_count:05d}", label=label, subject=list(subject),
                    base_broken=not base.healthy(), state=state.copy())
        self.tests[test.id] = test
        self.emit("test_request", test=test.id, label=label, subject=test.subject)
        if self.ci_free > 0:
            self._start_test(test)
        else:
            self.ci_waiting.append(test)
        return test.id

    def land(self, change: Change, evidence: str) -> None:
        """Land a change on main.

        `evidence` is either the id of a passed test whose subject includes the change,
        or "conflict_check" for strategies that land after only a textual check.
        """
        if change.id not in self.pending:
            raise InvariantViolation(f"{change.id} is not a pending submitted change")
        conflicts = self.main.state().conflicts(change)
        if conflicts:
            raise InvariantViolation(f"{change.id} lands with a textual conflict on {conflicts}")
        if evidence != "conflict_check":
            test = self.tests.get(evidence)
            if test is None or not test.passed or change.id not in test.subject:
                raise InvariantViolation(f"{change.id} lands without a passed test containing it ({evidence})")
        before = set(self.main.state().broken_edges())
        self.main._unlocked = True
        try:
            seq = self.main.land(change)
        finally:
            self.main._unlocked = False
        after = set(self.main.state().broken_edges())
        broke_main = bool(after - before) or change.defective
        self.pending.pop(change.id)
        self.emit("land", change=change.id, task=change.task_id, seq=seq, evidence=evidence,
                  defective=change.defective, broke_main=broke_main,
                  audit_flagged=change.touches_tests)
        self._update_health(f"land {change.id}")
        self._release(change)

    def cancel_test(self, test_id: str) -> None:
        """Cancel a test whose result no longer matters, freeing its machine."""
        test = self.tests[test_id]
        if test.passed is not None or test.cancelled:
            raise InvariantViolation(f"cannot cancel {test_id}: already finished or cancelled")
        test.cancelled = True
        if test.started_at is None:
            self.ci_waiting.remove(test)
            used = 0
        else:
            used = self.now - test.started_at
            self.ci_free += 1
        self.emit("test_cancelled", test=test.id, label=test.label, subject=test.subject, seconds=used)
        if test.started_at is not None and self.ci_waiting:
            self._start_test(self.ci_waiting.popleft())

    def revert(self, change_id: str, evidence: list[str]) -> None:
        """Revert a landed change and send its task back for rework."""
        if not self.main.is_landed(change_id):
            raise InvariantViolation(f"cannot revert {change_id}: not landed, or already reverted")
        for test_id in evidence:
            test = self.tests.get(test_id)
            if test is None or test.passed is not False:
                raise InvariantViolation(f"revert of {change_id} cites {test_id}, which is not a failed test")
        self.main._unlocked = True
        try:
            seq = self.main.revert(change_id)
        finally:
            self.main._unlocked = False
        task_id = self._landed_change(change_id)[0].task_id
        self.emit("revert", change=change_id, task=task_id, seq=seq, evidence=list(evidence))
        self.requeued.append(self.tasks[task_id])
        self._update_health(f"revert {change_id}")

    def reject(self, change: Change, reason: str) -> None:
        """Turn a submitted change away; its task goes back for rework."""
        if change.id not in self.pending:
            raise InvariantViolation(f"{change.id} is not a pending submitted change")
        # Ground truth for the scorer (strategies never see it): a change that is not
        # defective and fails its tests alone was broken by other changes, i.e. semantically.
        semantic = reason == "test_failed" and not change.defective
        self.emit("reject", change=change.id, task=change.task_id, reason=reason, semantic=semantic)
        self._requeue(change)

    def _landed_change(self, change_id: str) -> list[Change]:
        return [c for kind, _, c in self.main._ops if kind == "land" and c.id == change_id]


def resolve_params(run_config: RunConfig) -> RunConfig:
    """Fill in the strategy's defaults so every setting is pinned in the recording."""
    import inspect
    from dataclasses import replace

    from .strategies import STRATEGIES

    cls = STRATEGIES[run_config.strategy]
    defaults = {
        name: p.default for name, p in inspect.signature(cls.__init__).parameters.items()
        if name != "self" and p.default is not inspect.Parameter.empty
    }
    return replace(run_config, strategy_params={**defaults, **run_config.strategy_params})


def run_simulation(run_config: RunConfig, policy: AgentPolicy | None = None) -> list[str]:
    return Simulation(run_config, policy).run()
