# Build log

Dated notes on directing agents while building Trireme: what I asked for, what went wrong, and what it says about coordinating agents. Material for the write-up.

## 2026-12-08

- Started the design doc. Filled it in section by section with Claude asking questions; most answers chosen from drafts Claude proposed, so each needs a pass in my own words before review.

## 2026-12-08: M1

- Asked Claude to build M1 from the design doc. It built the scripted core in Python: in-memory repository, task generator, CI simulator, virtual clock, recorder, scorer, the batched merge queue and optimistic landing, plus the noise pilot.
- Replay is driven by the recording: agents' outputs are read back from it, the way recorded model responses will be in phase 2. All pilot runs replayed byte for byte.
- A determinism test runs the same simulation under two Python hash seeds, to catch set iteration order leaking into the event log.
- The pilot turned up two things the design doc didn't anticipate: the defect rate, a fixed parameter, decides whether optimistic landing is stable; and both strategies as designed use one of eight CI machines. Both are now open questions.
- A second agent reviewed the code against the design doc before pushing, as section 17 requires. It confirmed the engine and replay held up, and found that the primary metric could be gamed: a strategy that never tests scored three times the baseline. That and six smaller problems were fixed before the push. Lesson: the reviewer earned its place by attacking the metric with a deliberately bad strategy, which the tests written alongside the code never did.

## 2026-12-08: decisions after M1

- Made four decisions (defect rate as a dial, GitHub-style baseline, 8 CI machines for all, cap of 2 waiting changes) and had Claude build them.
- A second review found no corrupting bug, but showed that never testing at all ties or beats the baseline with 120-minute tests. Left as an open question with a known-failure test. Lesson: results here depend heavily on parameters and modelling choices that were picked, not measured.
