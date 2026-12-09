"""Baseline: a batched merge queue, modelled on GitHub's.

Changes queue in submission order and are grouped into batches of up to `batch_size`.
Like GitHub's merge queue, each batch is tested on top of main plus every batch ahead
of it, and up to `concurrency` batches are tested at once (GitHub's "build
concurrency"). The batch at the head of the queue lands when its test passes.

When the head batch fails, every batch behind it was tested on top of it, so those
tests are cancelled and their changes go back to the front of the queue. A failed
batch of more than one change is split in half and each half is tested again, down to
single changes, which are rejected.

Main is only ever changed by batches whose tests passed on exactly what main became,
so main stays healthy. `concurrency=1` gives the one-batch-at-a-time queue of M1
(which also had no cap on agents' waiting changes).

Like GitHub's queue, a change that conflicts with a batch still ahead of it is rejected
even though that batch may later fail; the change then goes back for rework. Design
doc section 8 records this.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..model import Change
from .base import LandingStrategy


@dataclass
class _Batch:
    members: list[Change]
    test_id: str
    passed: bool | None = None


class BatchedMergeQueue(LandingStrategy):
    name = "batched"

    def __init__(self, batch_size: int = 4, concurrency: int = 8):
        if batch_size < 1 or concurrency < 1:
            raise ValueError("batch_size and concurrency must be at least 1")
        self.batch_size = batch_size
        self.concurrency = concurrency
        self.queue: deque[Change] = deque()
        self.splits: deque[list[Change]] = deque()  # halves of failed batches, tested first
        self.in_flight: list[_Batch] = []  # in queue order; [0] is the head
        self.by_test: dict[str, _Batch] = {}

    def on_submit(self, change: Change) -> None:
        self.queue.append(change)
        self._fill()

    def _fill(self) -> None:
        while len(self.in_flight) < self.concurrency and (self.splits or self.queue):
            if self.splits:
                batch = self.splits.popleft()
            else:
                batch = [self.queue.popleft() for _ in range(min(self.batch_size, len(self.queue)))]
            # Speculate that every batch ahead passes: test on top of all of them.
            base = self.engine.main.snapshot()
            for ahead in self.in_flight:
                for change in ahead.members:
                    base.apply(change, base.seq + 1)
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
                entry = _Batch(members, test_id)
                self.in_flight.append(entry)
                self.by_test[test_id] = entry

    def on_test_result(self, test_id: str, passed: bool) -> None:
        entry = self.by_test.pop(test_id)
        entry.passed = passed
        self._advance()
        self._fill()

    def _advance(self) -> None:
        while self.in_flight and self.in_flight[0].passed is not None:
            head = self.in_flight.pop(0)
            if head.passed:
                for change in head.members:
                    self.engine.land(change, evidence=head.test_id)
                continue
            # The head failed. Everything behind it was tested on top of it: cancel those
            # tests and put their changes back at the front of the queue, in order.
            behind = self.in_flight
            self.in_flight = []
            for entry in behind:
                if entry.passed is None:
                    self.engine.cancel_test(entry.test_id)
                self.by_test.pop(entry.test_id, None)
            for entry in reversed(behind):
                self.queue.extendleft(reversed(entry.members))
            if len(head.members) > 1:
                mid = len(head.members) // 2
                self.splits.appendleft(head.members[mid:])
                self.splits.appendleft(head.members[:mid])
            else:
                self.engine.reject(head.members[0], "test_failed")
