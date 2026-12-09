"""Agent policies: where an agent's output comes from.

This is the record-and-replay seam. A scripted policy draws work time and defects from
a seeded random stream. A replay policy returns exactly what a recording says each
agent produced, the way phase 2 will return recorded model responses instead of
calling the model.
"""

from __future__ import annotations

import math
import random
from typing import Protocol

from .model import Change, RepoState
from .workload import Task, WorkloadConfig, build_change


class AgentPolicy(Protocol):
    def produce(
        self, agent: int, task: Task, attempt: int, base: RepoState, change_id: str
    ) -> tuple[int, Change]:
        """Return (work seconds, the change) for an agent starting a task now."""
        ...


class ScriptedPolicy:
    def __init__(self, cfg: WorkloadConfig):
        self.cfg = cfg
        self.rngs = [random.Random(f"{cfg.seed}:agent:{i}") for i in range(cfg.agents)]

    def produce(self, agent: int, task: Task, attempt: int, base: RepoState, change_id: str) -> tuple[int, Change]:
        rng = self.rngs[agent]
        minutes = self.cfg.work_minutes_median * math.exp(rng.gauss(0.0, self.cfg.work_sigma))
        if attempt > 0:
            minutes *= self.cfg.rework_factor
        seconds = max(60, round(minutes * 60))
        defective = rng.random() < self.cfg.defect_rate
        return seconds, build_change(task, base, change_id, agent, defective)


class ReplayDivergence(RuntimeError):
    """The engine asked for agent output the recording doesn't contain."""


class ReplayPolicy:
    def __init__(self, work_events: list[dict]):
        self.queues: dict[int, list[dict]] = {}
        for ev in work_events:
            self.queues.setdefault(ev["agent"], []).append(ev)
        self.positions: dict[int, int] = {}

    def produce(self, agent: int, task: Task, attempt: int, base: RepoState, change_id: str) -> tuple[int, Change]:
        pos = self.positions.get(agent, 0)
        queue = self.queues.get(agent, [])
        if pos >= len(queue):
            raise ReplayDivergence(f"agent {agent} has no recorded output at position {pos}")
        ev = queue[pos]
        self.positions[agent] = pos + 1
        change = Change.from_json(ev["change"])
        if change.task_id != task.id or change.id != change_id:
            raise ReplayDivergence(
                f"agent {agent} position {pos}: recorded {change.id}/{change.task_id}, "
                f"engine asked for {change_id}/{task.id}"
            )
        return ev["seconds"], change
