"""The scorer: every metric in design doc section 9, computed from a recording alone.

The scorer never sees live state. It reads the event log, so a replayed run and the
original must score identically.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from statistics import median


@dataclass
class Score:
    strategy: str
    seed: int
    hours: float
    good: int
    landed: int
    reverted: int
    broken_minutes: float
    revert_penalty: float
    good_per_hour: float  # primary metric
    main_health_share: float
    time_to_recover_min: float | None  # median; a lower bound if main ends broken
    recoveries: int
    unrecovered_min: float  # how long main had been broken when the run ended
    wasted_ci_share: float
    test_minutes: float
    submitted: int
    conflicts_per_100: float
    semantic_breakage_per_100: float
    duplicated_per_100: float
    rework_per_100: float
    tokens_per_good: float | None

    def to_json(self) -> dict:
        return asdict(self)


class ReconciliationError(RuntimeError):
    pass


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def score_events(events: list[dict]) -> Score:
    start = events[0]
    if start["type"] != "run_start":
        raise ValueError("recording must begin with run_start")
    end = events[-1]
    if end["type"] != "run_end":
        raise ValueError("recording must end with run_end")
    cfg = start["config"]
    horizon = cfg["workload"]["run_hours"] * 3600
    hours = horizon / 3600

    land: dict[str, dict] = {}
    revert: dict[str, dict] = {}
    submitted: dict[str, dict] = {}
    rejects: list[dict] = []
    tests: list[dict] = []
    health: list[dict] = []
    attempts: dict[str, list[tuple[int, int, int]]] = {}  # task -> [(start, end, agent)]
    open_claims: dict[int, tuple[str, int]] = {}  # agent -> (task, start)
    for ev in events:
        kind = ev["type"]
        if kind == "land":
            land[ev["change"]] = ev
        elif kind == "revert":
            revert[ev["change"]] = ev
        elif kind == "submit":
            submitted[ev["change"]] = ev
            task, began = open_claims.pop(ev["agent"])
            attempts.setdefault(task, []).append((began, ev["t"], ev["agent"]))
        elif kind == "reject":
            rejects.append(ev)
        elif kind in ("test_end", "test_cancelled"):
            tests.append(ev)
        elif kind == "health":
            health.append(ev)
        elif kind == "claim":
            open_claims[ev["agent"]] = (ev["task"], ev["t"])
    for agent, (task, began) in open_claims.items():
        attempts.setdefault(task, []).append((began, horizon, agent))

    # Reconcile the log against the engine's own count of main at the end of the run.
    if not set(revert) <= set(land):
        raise ReconciliationError("a revert names a change that never landed")
    if not set(land) <= set(submitted):
        raise ReconciliationError("a landed change was never submitted")
    if "live_landings" in end and (
        len(land) - len(revert) != end["live_landings"] or len(revert) != end["reverts"]
    ):
        raise ReconciliationError(
            f"log has {len(land)} landings and {len(revert)} reverts; engine ended with "
            f"{end['live_landings']} live landings and {end['reverts']} reverts"
        )

    # Good changes: landed, never reverted, not defective, didn't break main, not flagged.
    good_ids = {
        cid for cid, ev in land.items()
        if cid not in revert and not ev["defective"] and not ev["broke_main"] and not ev["audit_flagged"]
    }
    good = len(good_ids)

    # Broken time, from ground-truth health events, each minute counted once and
    # including breakage still open at the end of the run.
    broken_seconds = 0
    intervals: list[float] = []
    is_healthy, broke_at = True, 0
    for ev in health:
        if ev["healthy"] and not is_healthy:
            broken_seconds += ev["t"] - broke_at
            intervals.append((ev["t"] - broke_at) / 60)
        elif not ev["healthy"] and is_healthy:
            broke_at = ev["t"]
        is_healthy = ev["healthy"]
    unrecovered = 0.0
    if not is_healthy:
        broken_seconds += horizon - broke_at
        unrecovered = (horizon - broke_at) / 60
    broken_minutes = broken_seconds / 60

    # Primary metric. Every minute main is broken costs the good changes the run lands
    # in a minute on average, so (G - P) / H equals good per hour times health share.
    minutes = horizon / 60
    penalty = broken_minutes * good / minutes
    good_per_hour = (good - penalty) / hours

    recovery_samples = intervals + ([unrecovered] if unrecovered else [])

    # Wasted CI: a test's minutes are shared across its subject changes; the share for
    # changes that didn't end good is wasted, and all of it if the base was broken.
    total_test = sum(t["seconds"] for t in tests)
    wasted = 0.0
    for t in tests:
        if t["type"] == "test_cancelled" or t["base_broken"] or not t["subject"]:
            wasted += t["seconds"]
        else:
            bad = sum(1 for c in t["subject"] if c not in good_ids)
            wasted += t["seconds"] * bad / len(t["subject"])

    n_sub = len(submitted)
    conflicts = sum(1 for r in rejects if r["reason"] == "conflict")
    semantic_ids = {c for c, ev in land.items() if ev["broke_main"] and not ev["defective"]}
    semantic_ids |= {r["change"] for r in rejects if r.get("semantic")}
    duplicated = 0
    for spans in attempts.values():
        if any(a[2] != b[2] and a[0] < b[1] and b[0] < a[1] for i, a in enumerate(spans) for b in spans[i + 1:]):
            duplicated += 1
    rework = len(rejects) + len(revert)

    def per100(x: int, n: int) -> float:
        return round(100 * x / n, 2) if n else 0.0

    return Score(
        strategy=cfg["strategy"],
        seed=cfg["workload"]["seed"],
        hours=hours,
        good=good,
        landed=len(land),
        reverted=len(revert),
        broken_minutes=round(broken_minutes, 2),
        revert_penalty=round(penalty, 4),
        good_per_hour=round(good_per_hour, 4),
        main_health_share=round(1 - broken_seconds / horizon, 4),
        time_to_recover_min=round(median(recovery_samples), 2) if recovery_samples else None,
        recoveries=len(intervals),
        unrecovered_min=round(unrecovered, 2),
        wasted_ci_share=round(wasted / total_test, 4) if total_test else 0.0,
        test_minutes=total_test / 60,
        submitted=n_sub,
        conflicts_per_100=per100(conflicts, n_sub),
        semantic_breakage_per_100=per100(len(semantic_ids), n_sub),
        duplicated_per_100=per100(duplicated, len(attempts)),
        rework_per_100=per100(rework, n_sub),
        tokens_per_good=None,  # scripted agents use no tokens
    )


def score_lines(lines: list[str]) -> Score:
    return score_events([json.loads(line) for line in lines])


def score_file(path: str) -> Score:
    return score_events(load(path))
