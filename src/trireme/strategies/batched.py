"""Baseline: a batched merge queue, like GitHub's.

Changes queue in submission order. One batch at a time is tested on top of main; a
passing batch lands as a whole, and a failing batch is split in half and each half is
tested again, down to single changes, which are rejected. Main is only ever changed by
tested batches, so main stays healthy; the cost is throughput.
"""

from __future__ import annotations

from collections import deque

from ..model import Change
from .base import LandingStrategy


class BatchedMergeQueue(LandingStrategy):
    name = "batched"

    def __init__(self, batch_size: int = 4):
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.batch_size = batch_size
        self.queue: deque[Change] = deque()
        self.splits: deque[list[Change]] = deque()  # halves of failed batches, tested first
        self.in_flight: tuple[str, list[Change]] | None = None

    def on_submit(self, change: Change) -> None:
        self.queue.append(change)
        self._start_next()

    def _start_next(self) -> None:
        while self.in_flight is None:
            if self.splits:
                batch = self.splits.popleft()
            elif self.queue:
                batch = [self.queue.popleft() for _ in range(min(self.batch_size, len(self.queue)))]
            else:
                return
            base = self.engine.main.snapshot()
            state = base.copy()
            members: list[Change] = []
            for change in batch:
                if state.conflicts(change):
                    self.engine.reject(change, "conflict")
                    continue
                state.apply(change, state.seq + 1)
                members.append(change)
            if members:
                test_id = self.engine.request_test(base, state, [c.id for c in members], "batch")
                self.in_flight = (test_id, members)

    def on_test_result(self, test_id: str, passed: bool) -> None:
        assert self.in_flight is not None and self.in_flight[0] == test_id
        _, members = self.in_flight
        self.in_flight = None
        if passed:
            for change in members:
                self.engine.land(change, evidence=test_id)
        elif len(members) > 1:
            mid = len(members) // 2
            self.splits.appendleft(members[mid:])
            self.splits.appendleft(members[:mid])
        else:
            self.engine.reject(members[0], "test_failed")
        self._start_next()
