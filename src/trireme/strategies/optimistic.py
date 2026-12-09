"""Optimistic landing, the approach Anthropic describes for Scion.

A change lands as soon as it passes a textual conflict check. CI then tests main's
head after the fact. When a head test fails, a binary search over the unverified
landings finds the first one whose prefix of main is broken, and that change is
reverted. Main can be broken for a while; the gain is that landing never waits on CI.

`parallel_probes` sets how many prefixes a bisect step tests at once. 1 is a plain
binary search, one CI run at a time; k > 1 splits the range into k + 1 parts per step.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..model import Change
from .base import LandingStrategy


@dataclass
class _Bisect:
    candidates: list[tuple[int, Change]]
    lo: int
    hi: int
    failed_tests: list[str]
    probes: dict[str, int] = field(default_factory=dict)  # test id -> candidate index
    results: dict[int, bool] = field(default_factory=dict)


class OptimisticLanding(LandingStrategy):
    name = "optimistic"

    def __init__(self, parallel_probes: int = 1) -> None:
        if parallel_probes < 1:
            raise ValueError("parallel_probes must be at least 1")
        self.parallel_probes = parallel_probes
        self.verified_seq = 0  # main up to this seq is known healthy
        self.head_test: tuple[str, int] | None = None  # (test id, seq under test)
        self.bisect: _Bisect | None = None

    def on_submit(self, change: Change) -> None:
        if self.engine.main.state().conflicts(change):
            self.engine.reject(change, "conflict")
            return
        self.engine.land(change, evidence="conflict_check")
        self._maybe_test_head()

    def _busy(self) -> bool:
        return self.head_test is not None or self.bisect is not None

    def _maybe_test_head(self) -> None:
        if self._busy():
            return
        main = self.engine.main
        head = main.seq
        if head <= self.verified_seq:
            return
        subject = [c.id for _, c in main.landings_between(self.verified_seq, head)]
        if not subject:
            # Only reverts since the last verification: nothing new to test.
            self.verified_seq = head
            return
        test_id = self.engine.request_test(main.build(self.verified_seq), main.snapshot(), subject, "head")
        self.head_test = (test_id, head)

    def on_test_result(self, test_id: str, passed: bool) -> None:
        if self.head_test is not None and self.head_test[0] == test_id:
            _, head = self.head_test
            self.head_test = None
            if passed:
                self.verified_seq = max(self.verified_seq, head)
            else:
                candidates = self.engine.main.landings_between(self.verified_seq, head)
                self.bisect = _Bisect(candidates, 0, len(candidates) - 1, [test_id])
                self._step_bisect()
                return
            self._maybe_test_head()
            return
        assert self.bisect is not None and test_id in self.bisect.probes
        b = self.bisect
        b.results[b.probes[test_id]] = passed
        if not passed:
            b.failed_tests.append(test_id)
        if len(b.results) < len(b.probes):
            return  # wait for the rest of this step's probes
        failing = [i for i, ok in b.results.items() if not ok]
        new_hi = min(failing) if failing else b.hi
        passing = [i for i, ok in b.results.items() if ok and i < new_hi]
        if passing:
            self.verified_seq = max(self.verified_seq, b.candidates[max(passing)][0])
            b.lo = max(passing) + 1
        b.hi = new_hi
        b.probes, b.results = {}, {}
        self._step_bisect()

    def _step_bisect(self) -> None:
        b = self.bisect
        assert b is not None
        if not b.candidates:
            # The head test failed but no unreverted landing is in range (a revert broke a
            # change verified earlier). Widen the range to all of main and search again.
            self.verified_seq = 0
            self.bisect = None
            self._maybe_test_head()
            return
        if b.lo >= b.hi:
            culprit_seq, culprit = b.candidates[b.lo]
            self.bisect = None
            self.engine.revert(culprit.id, evidence=b.failed_tests)
            # Changes verified on top of the culprit may now be broken by its revert.
            self.verified_seq = min(self.verified_seq, culprit_seq - 1)
            self._maybe_test_head()
            return
        main = self.engine.main
        span = b.hi - b.lo
        k = min(self.parallel_probes, span)
        positions = sorted({b.lo + (span * (i + 1)) // (k + 1) for i in range(k)})
        base = main.build(self.verified_seq)
        for index in positions:
            subject = [c.id for _, c in b.candidates[: index + 1]]
            test_id = self.engine.request_test(base, main.build(b.candidates[index][0]), subject, "probe")
            b.probes[test_id] = index
