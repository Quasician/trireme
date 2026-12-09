"""The workload: run configuration, the synthetic repository, and the stream of tasks.

The difficulty dials from design doc section 7 are `overlap`, `test_minutes` and
`defect_rate`. Everything else here is held fixed across a sweep.

Overlap works through a small hot set of symbols: each time a task picks a symbol to
work on, it picks from the hot set with probability `overlap`, and from the rest
otherwise. Higher overlap means more concurrent tasks touch the same code.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field

from .model import Change, RepoState, sorted_unique

TASK_KINDS = ("modify", "add", "signature")


@dataclass(frozen=True)
class WorkloadConfig:
    # The two dials
    overlap: float = 0.2
    test_minutes: int = 15
    defect_rate: float = 0.05  # third dial (design doc section 7): 0.01, 0.05, 0.15
    # Varied in sweeps, fixed within a run
    agents: int = 8
    seed: int = 1
    # Held fixed (design doc section 10)
    max_pending_per_agent: int = 2  # an agent waits at this many changes not yet landed; 0 = no cap
    run_hours: int = 8
    files: int = 20
    symbols_per_file: int = 10
    calls_per_symbol: int = 2
    hot_fraction: float = 0.05
    ci_machines: int = 8
    work_minutes_median: float = 20.0
    work_sigma: float = 0.5
    rework_factor: float = 0.5
    mix_modify: float = 0.5
    mix_add: float = 0.3  # the rest are signature changes
    modify_adds_call: float = 0.5


@dataclass(frozen=True)
class RunConfig:
    workload: WorkloadConfig
    strategy: str
    strategy_params: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        w = self.workload
        for name in ("overlap", "defect_rate", "hot_fraction"):
            if not 0.0 <= getattr(w, name) <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")
        if w.test_minutes < 1 or w.agents < 1 or w.run_hours < 1 or w.ci_machines < 1:
            raise ValueError("test_minutes, agents, run_hours and ci_machines must be at least 1")
        if w.max_pending_per_agent < 0:
            raise ValueError("max_pending_per_agent must be 0 (no cap) or more")

    def to_json(self) -> dict:
        return {
            "workload": asdict(self.workload),
            "strategy": self.strategy,
            "strategy_params": dict(sorted(self.strategy_params.items())),
        }

    @staticmethod
    def from_json(d: dict) -> "RunConfig":
        return RunConfig(
            workload=WorkloadConfig(**d["workload"]),
            strategy=d["strategy"],
            strategy_params=dict(d["strategy_params"]),
        )


@dataclass(frozen=True)
class Task:
    id: str
    kind: str  # "modify", "add" or "signature"
    target: str
    call: str | None = None  # modify: a symbol the change starts calling
    new_symbol: str | None = None  # add: the name of the new function

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "target": self.target, "call": self.call, "new_symbol": self.new_symbol}


def symbol_names(cfg: WorkloadConfig) -> list[str]:
    return [f"f{f:02d}.s{s:02d}" for f in range(cfg.files) for s in range(cfg.symbols_per_file)]


def initial_repo(cfg: WorkloadConfig) -> RepoState:
    rng = random.Random(f"{cfg.seed}:repo")
    names = symbol_names(cfg)
    state = RepoState()
    for name in names:
        state.versions[name] = 0
    for name in names:
        others = [n for n in names if n != name]
        for callee in rng.sample(others, cfg.calls_per_symbol):
            state.edges[(name, callee)] = 0
    return state


class TaskGenerator:
    def __init__(self, cfg: WorkloadConfig):
        self.cfg = cfg
        self.rng = random.Random(f"{cfg.seed}:tasks")
        names = symbol_names(cfg)
        shuffled = list(names)
        self.rng.shuffle(shuffled)
        k = max(1, round(cfg.hot_fraction * len(names)))
        self.hot = sorted(shuffled[:k])
        self.cold = sorted(shuffled[k:])
        self.count = 0

    def pick(self) -> str:
        pool = self.hot if self.rng.random() < self.cfg.overlap else self.cold
        return self.rng.choice(pool)

    def next(self) -> Task:
        self.count += 1
        task_id = f"t{self.count:05d}"
        r = self.rng.random()
        target = self.pick()
        if r < self.cfg.mix_modify:
            call = None
            if self.rng.random() < self.cfg.modify_adds_call:
                candidate = self.pick()
                call = candidate if candidate != target else None
            return Task(task_id, "modify", target, call=call)
        if r < self.cfg.mix_modify + self.cfg.mix_add:
            file = target.split(".")[0]
            return Task(task_id, "add", target, new_symbol=f"{file}.n{self.count:05d}")
        return Task(task_id, "signature", target)


def build_change(task: Task, base: RepoState, change_id: str, agent: int, defective: bool) -> Change:
    """The change an agent produces for a task, written against its base snapshot of main."""
    if task.kind == "modify":
        new_edges = ()
        if task.call is not None and task.call in base.versions:
            new_edges = ((task.target, task.call, base.versions[task.call]),)
        return Change(
            id=change_id, task_id=task.id, agent=agent, base=base.seq,
            writes=(task.target,), new_edges=new_edges, defective=defective,
        )
    if task.kind == "add":
        assert task.new_symbol is not None
        return Change(
            id=change_id, task_id=task.id, agent=agent, base=base.seq,
            writes=(task.new_symbol,), new_symbols=(task.new_symbol,),
            new_edges=((task.new_symbol, task.target, base.versions[task.target]),),
            defective=defective,
        )
    if task.kind == "signature":
        callers = base.callers_of(task.target)
        return Change(
            id=change_id, task_id=task.id, agent=agent, base=base.seq,
            writes=sorted_unique([task.target, *callers]),
            api_changes=(task.target,),
            updated_edges=tuple((caller, task.target) for caller in callers),
            defective=defective,
        )
    raise ValueError(f"unknown task kind {task.kind}")
