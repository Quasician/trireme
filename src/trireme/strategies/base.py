"""The landing-strategy interface: the main swap point in Trireme (design doc section 6).

A strategy decides when and against which base each submitted change is tested, and
when it lands. It may only act through the engine:

    engine.now                       virtual time in seconds
    engine.main                      main's history (read only: state(), snapshot(),
                                     build(seq), landings_between(lo, hi), seq)
    engine.request_test(base, state, subject, label) -> test id
    engine.land(change, evidence)    evidence: a passed test id, or "conflict_check"
    engine.revert(change_id, evidence)  evidence: failed test ids
    engine.reject(change, reason)

The engine calls on_submit() when an agent submits a change and on_test_result() when
a test the strategy requested finishes. Strategies must not change RepoState objects
they get from main; take snapshot() or copy() first.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..model import Change
    from ..sim import Simulation


class LandingStrategy(ABC):
    name: str = "abstract"

    def attach(self, engine: "Simulation") -> None:
        self.engine = engine

    @abstractmethod
    def on_submit(self, change: "Change") -> None: ...

    @abstractmethod
    def on_test_result(self, test_id: str, passed: bool) -> None: ...
