"""In-memory model of a repository, the changes agents make to it, and main's history.

The repository is a set of symbols (functions). Each symbol is also a region of code
that a change can write. Symbols call each other through edges; an edge records the
signature version of the callee that the caller was written against. Main is healthy
when every edge matches its callee's current signature and no defective change is
present.

Two kinds of failure fall out of this model:

* Textual conflict: a change writes a region that main changed after the change's base.
* Semantic breakage: changes merge cleanly but leave an edge pointing at a signature
  version that no longer exists (the fetch() rename scenario in design doc section 2).

Everything that iterates over a set or dict does so in sorted order, so runs are
byte-for-byte deterministic regardless of Python's hash seed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

Edge = tuple[str, str]  # (caller, callee)


@dataclass(frozen=True)
class Change:
    """One proposed change, as an agent submits it."""

    id: str
    task_id: str
    agent: int
    base: int  # main's sequence number when the agent started
    writes: tuple[str, ...]
    new_symbols: tuple[str, ...] = ()
    api_changes: tuple[str, ...] = ()
    updated_edges: tuple[Edge, ...] = ()
    new_edges: tuple[tuple[str, str, int], ...] = ()  # (caller, callee, expected version)
    defective: bool = False
    touches_tests: bool = False

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "agent": self.agent,
            "base": self.base,
            "writes": list(self.writes),
            "new_symbols": list(self.new_symbols),
            "api_changes": list(self.api_changes),
            "updated_edges": [list(e) for e in self.updated_edges],
            "new_edges": [list(e) for e in self.new_edges],
            "defective": self.defective,
            "touches_tests": self.touches_tests,
        }

    @staticmethod
    def from_json(d: dict) -> "Change":
        return Change(
            id=d["id"],
            task_id=d["task_id"],
            agent=d["agent"],
            base=d["base"],
            writes=tuple(d["writes"]),
            new_symbols=tuple(d["new_symbols"]),
            api_changes=tuple(d["api_changes"]),
            updated_edges=tuple((a, b) for a, b in d["updated_edges"]),
            new_edges=tuple((a, b, v) for a, b, v in d["new_edges"]),
            defective=d["defective"],
            touches_tests=d["touches_tests"],
        )


@dataclass
class RepoState:
    """A snapshot of the repository at some point in main's history."""

    seq: int = 0
    versions: dict[str, int] = field(default_factory=dict)
    edges: dict[Edge, int] = field(default_factory=dict)
    touched: dict[str, int] = field(default_factory=dict)  # region -> seq that last wrote it
    defects: set[str] = field(default_factory=set)

    def copy(self) -> "RepoState":
        return RepoState(
            seq=self.seq,
            versions=dict(self.versions),
            edges=dict(self.edges),
            touched=dict(self.touched),
            defects=set(self.defects),
        )

    def conflicts(self, change: Change) -> list[str]:
        """Regions the change writes that were changed after its base: a textual conflict."""
        return sorted(r for r in change.writes if self.touched.get(r, -1) > change.base)

    def apply(self, change: Change, seq: int) -> None:
        """Apply a change without checking for conflicts."""
        for s in change.new_symbols:
            self.versions[s] = 0
        for s in change.api_changes:
            if s in self.versions:
                self.versions[s] += 1
        for edge in change.updated_edges:
            if edge in self.edges and edge[1] in self.versions:
                self.edges[edge] = self.versions[edge[1]]
        for caller, callee, expected in change.new_edges:
            self.edges[(caller, callee)] = expected
        for region in change.writes:
            self.touched[region] = seq
        if change.defective:
            self.defects.add(change.id)
        self.seq = seq

    def broken_edges(self) -> list[Edge]:
        return sorted(e for e, expected in self.edges.items() if self.versions.get(e[1]) != expected)

    def healthy(self) -> bool:
        if self.defects:
            return False
        return all(self.versions.get(callee) == expected for (_, callee), expected in self.edges.items())

    def callers_of(self, symbol: str) -> list[str]:
        return sorted(caller for (caller, callee) in self.edges if callee == symbol)


class MutationNotAllowed(RuntimeError):
    """Raised when anything other than the landing engine tries to change main."""


class Main:
    """Main's history as an ordered log of land and revert operations.

    Only the engine may change main: land() and revert() raise unless the engine has
    unlocked it for the duration of the call.
    """

    def __init__(self, initial: RepoState):
        self._initial = initial.copy()
        self._ops: list[tuple[str, int, Change]] = []
        self._landed_seq: dict[str, int] = {}
        self._reverted: set[str] = set()
        self._state = initial.copy()
        self._seq = 0
        self._unlocked = False

    @property
    def seq(self) -> int:
        return self._seq

    def state(self) -> RepoState:
        """The live state. Read it; never change it. Use snapshot() for a copy."""
        return self._state

    def snapshot(self) -> RepoState:
        return self._state.copy()

    def is_landed(self, change_id: str) -> bool:
        return change_id in self._landed_seq and change_id not in self._reverted

    def landed_seq(self, change_id: str) -> int:
        return self._landed_seq[change_id]

    def land(self, change: Change) -> int:
        if not self._unlocked:
            raise MutationNotAllowed("only the engine may land changes on main")
        self._seq += 1
        self._ops.append(("land", self._seq, change))
        self._landed_seq[change.id] = self._seq
        self._state.apply(change, self._seq)
        return self._seq

    def revert(self, change_id: str) -> int:
        if not self._unlocked:
            raise MutationNotAllowed("only the engine may revert changes on main")
        if not self.is_landed(change_id):
            raise ValueError(f"cannot revert {change_id}: not landed, or already reverted")
        change = next(c for kind, _, c in self._ops if kind == "land" and c.id == change_id)
        self._seq += 1
        self._ops.append(("revert", self._seq, change))
        self._reverted.add(change_id)
        self._state = self.build(self._seq)
        return self._seq

    def build(self, upto: int) -> RepoState:
        """Main as of seq `upto`, with every change reverted so far left out.

        Leaving out all known-bad changes, not only those reverted by `upto`, is what a
        bisect over history needs: each prefix is judged without culprits already found.
        """
        state = self._initial.copy()
        for kind, seq, change in self._ops:
            if seq > upto:
                break
            if kind == "land":
                if change.id not in self._reverted:
                    state.apply(change, seq)
            else:
                for region in change.writes:
                    state.touched[region] = seq
        state.seq = upto
        return state

    def landings_between(self, lo: int, hi: int) -> list[tuple[int, Change]]:
        """Landed, unreverted changes with lo < seq <= hi, in landing order."""
        return [
            (seq, c)
            for kind, seq, c in self._ops
            if kind == "land" and lo < seq <= hi and c.id not in self._reverted
        ]


def sorted_unique(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(items)))
