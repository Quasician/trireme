"""Command line: trireme run | score | replay | pilot."""

from __future__ import annotations

import argparse
import json
import os
import sys

from .pilot import report, run_pilot
from .replay import read_lines, verify
from .scorer import score_file, score_lines
from .sim import run_simulation
from .strategies import STRATEGIES
from .workload import RunConfig, WorkloadConfig


def _cell(args: argparse.Namespace) -> WorkloadConfig:
    return WorkloadConfig(
        overlap=args.overlap, test_minutes=args.test_minutes, defect_rate=args.defect_rate,
        agents=args.agents, run_hours=args.hours, seed=args.seed,
        max_pending_per_agent=args.max_pending,
    )


def _strategy_params(args: argparse.Namespace) -> dict:
    if args.strategy == "batched":
        return {"batch_size": args.batch_size, "concurrency": args.concurrency}
    return {"parallel_probes": args.parallel_probes}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="trireme")
    sub = p.add_subparsers(dest="command", required=True)

    def cell_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--overlap", type=float, default=0.2)
        sp.add_argument("--test-minutes", type=int, default=15)
        sp.add_argument("--defect-rate", type=float, default=0.05)
        sp.add_argument("--max-pending", type=int, default=2, help="changes an agent may have waiting to land; 0 = no cap")
        sp.add_argument("--agents", type=int, default=8)
        sp.add_argument("--hours", type=int, default=8)
        sp.add_argument("--seed", type=int, default=1)

    r = sub.add_parser("run", help="run one simulation and write its recording")
    r.add_argument("--strategy", choices=sorted(STRATEGIES), required=True)
    r.add_argument("--batch-size", type=int, default=4)
    r.add_argument("--concurrency", type=int, default=8)
    r.add_argument("--parallel-probes", type=int, default=8)
    r.add_argument("--out", required=True)
    cell_args(r)

    s = sub.add_parser("score", help="score a recording")
    s.add_argument("recording")

    v = sub.add_parser("replay", help="replay a recording and check it matches byte for byte")
    v.add_argument("recording")

    pl = sub.add_parser("pilot", help="run the noise pilot")
    pl.add_argument("--seeds", type=int, default=30)
    pl.add_argument("--report", default="docs/results/m1-noise-pilot.md")
    pl.add_argument("--recordings", default="recordings/pilot")
    pl.add_argument("--batch-size", type=int, default=4)
    pl.add_argument("--concurrency", type=int, default=8)
    pl.add_argument("--parallel-probes", type=int, default=8)
    cell_args(pl)

    args = p.parse_args(argv)

    if args.command == "run":
        config = RunConfig(_cell(args), args.strategy, _strategy_params(args))
        lines = run_simulation(config)
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(json.dumps(score_lines(lines).to_json(), indent=2))
        return 0
    if args.command == "score":
        print(json.dumps(score_file(args.recording).to_json(), indent=2))
        return 0
    if args.command == "replay":
        result = verify(read_lines(args.recording))
        print(json.dumps(result.__dict__, indent=2))
        return 0 if result.identical and result.scores_equal else 1
    if args.command == "pilot":
        cell = _cell(args)
        strategies = [
            ("batched", {"batch_size": args.batch_size, "concurrency": args.concurrency}),
            ("optimistic", {"parallel_probes": args.parallel_probes}),
        ]
        results, problems = run_pilot(cell, strategies, list(range(1, args.seeds + 1)), args.recordings)
        text = report(cell, results, problems, dict(strategies))
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
        print(text)
        return 1 if problems else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
