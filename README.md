# Trireme

A benchmark and harness for measuring how well teams of coding agents work on one shared codebase: how fast they land changes, and how long the main branch stays healthy while they do.

**Status:** M1 done. The scripted core runs, replays exactly, and has a noise pilot. See [docs/results/m1-findings.md](docs/results/m1-findings.md).

## Start here

- [docs/design.md](docs/design.md): the design doc
- [docs/build-log.md](docs/build-log.md): dated notes on directing agents while building Trireme
- [docs/results/](docs/results/): results, one file per experiment

## Running it

Python 3.11 or later, no dependencies. From the repository root:

```
pip install -e ".[dev]"

trireme run --strategy batched --overlap 0.2 --test-minutes 15 --out recordings/run.jsonl
trireme run --strategy optimistic --parallel-probes 8 --out recordings/opt.jsonl
trireme score recordings/run.jsonl
trireme replay recordings/run.jsonl     # exits 1 unless the replay matches byte for byte
trireme pilot --seeds 10                # writes docs/results/m1-noise-pilot.md

python -m pytest
```

Without installing, prefix commands with `PYTHONPATH=src python -m` (for example `PYTHONPATH=src python -m trireme pilot`).

## Layout

- `src/trireme/model.py`: repository, changes and main's history
- `src/trireme/workload.py`: run configuration, synthetic repository, task stream
- `src/trireme/agents.py`: scripted and replay agent policies (the record-and-replay seam)
- `src/trireme/sim.py`: the engine: virtual clock, CI simulator, landing API, invariants
- `src/trireme/strategies/`: landing strategies behind one interface (`base.py`)
- `src/trireme/scorer.py`: every metric, computed from a recording alone
- `src/trireme/replay.py`, `pilot.py`, `cli.py`

## Licence

MIT. See [LICENSE](LICENSE).
