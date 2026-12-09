"""Exact replay: re-run a recording with agent output taken from the recording itself.

A faithful replay reproduces the event log byte for byte and scores identically
(design doc section 11).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .agents import ReplayDivergence, ReplayPolicy
from .scorer import score_lines
from .sim import run_simulation
from .workload import RunConfig


@dataclass
class ReplayResult:
    identical: bool
    scores_equal: bool
    original_lines: int
    replay_lines: int
    first_difference: int | None  # 0-based line index
    error: str | None = None


def replay_lines(original: list[str]) -> list[str]:
    events = [json.loads(line) for line in original]
    config = RunConfig.from_json(events[0]["config"])
    work = [ev for ev in events if ev["type"] == "work"]
    return run_simulation(config, ReplayPolicy(work))


def verify(original: list[str]) -> ReplayResult:
    try:
        replayed = replay_lines(original)
    except ReplayDivergence as err:
        return ReplayResult(False, False, len(original), 0, None, str(err))
    first = next((i for i, (a, b) in enumerate(zip(original, replayed)) if a != b), None)
    if first is None and len(original) != len(replayed):
        first = min(len(original), len(replayed))
    identical = first is None
    return ReplayResult(
        identical=identical,
        scores_equal=score_lines(original) == score_lines(replayed),
        original_lines=len(original),
        replay_lines=len(replayed),
        first_difference=first,
    )


def read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f if line.strip()]
