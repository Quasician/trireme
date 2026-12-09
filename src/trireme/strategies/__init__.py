"""Landing strategies. Each sits behind the interface in base.py."""

from __future__ import annotations

from .base import LandingStrategy
from .batched import BatchedMergeQueue
from .optimistic import OptimisticLanding

STRATEGIES: dict[str, type[LandingStrategy]] = {
    BatchedMergeQueue.name: BatchedMergeQueue,
    OptimisticLanding.name: OptimisticLanding,
}


def make_strategy(name: str, params: dict) -> LandingStrategy:
    try:
        cls = STRATEGIES[name]
    except KeyError:
        raise ValueError(f"unknown strategy {name!r}; known: {sorted(STRATEGIES)}") from None
    return cls(**params)


__all__ = ["LandingStrategy", "STRATEGIES", "make_strategy"]
