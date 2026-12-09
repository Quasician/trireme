# M1 findings

Drafted by Claude for review, 2026-12-08. Numbers come from `trireme pilot` on the pilot cell (overlap 0.2, 15-minute tests, 8 agents, 8 virtual hours, 8 CI machines), after the fixes from the second-agent review. The generated tables are in [m1-noise-pilot.md](m1-noise-pilot.md).

## Exit criterion

M1's exit criterion is met: one cell runs end to end over 10 seeds, every run replays byte for byte from its recording with identical scores, and the noise pilot is done.

## What the pilot found

**1. Thirty seeds are enough for the baseline, not for optimistic landing.** At 10 seeds the baseline's 95% interval is 21.6% of its mean; at 30 seeds it is 16.8%, inside the 20% bar. Optimistic landing's interval stays wide (46% at 30 seeds) because its runs are unstable (finding 2). The sweep uses 30 seeds per configuration.

**2. At a 5% defect rate, optimistic landing can't keep up.** Changes that break main land about 1.16 times an hour; bisecting and reverting clears about 0.54 an hour. Breakage piles up, main is healthy 17% of the time, and all 30 runs end with main broken. The condition for optimistic landing to work is that breaks arrive more slowly than the repair loop clears them. The defect rate is a fixed parameter (5%) chosen for M1, and it decides this more than either dial does.

**3. Both strategies, as designed, use one CI machine of eight.** The baseline tests one batch at a time and optimistic landing bisects one probe at a time.

| Variant (10 seeds) | Batched good/hour | Optimistic good/hour | Optimistic main healthy |
|---|---|---|---|
| As designed: batch size 4, one probe at a time | 6.12 | 3.23 | 16.8% |
| Optimistic bisects 8 probes at a time | 6.12 | 6.05 | 31.5% |
| Baseline batch size 8 | 6.97 | 3.23 | 16.8% |

With parallel bisecting, optimistic landing ties the baseline (difference 0.07 good changes per hour, 95% interval −1.66 to 1.88). How much CI each strategy may use changes the result, so it has to be decided before the sweep.

**4. The primary metric now resists gaming.** A reference strategy that lands everything after a conflict check and never tests or reverts scores 2.05 good changes per hour with main healthy 10.7%, below both real strategies. A regression test keeps it that way.

## What the review changed

A second agent reviewed M1 against the design doc. It confirmed that the engine, strategies and replay hold up (36 extreme configurations replayed byte for byte; 7,215 reverts across 360 runs all picked a genuine culprit), and found seven problems, all fixed before pushing:

1. The primary metric could be gamed: breakage never reverted cost nothing, and overlapping broken time was charged more than once. A never-testing strategy scored three times the baseline. Now each broken minute is charged once.
2. Time to recover ignored breakage still open at the end, understating it badly (68.5 minutes reported; at least 304 in fact).
3. Semantic breakage was measured at submission, not at merge.
4. Wasted CI counted a test as useful if any one of its changes ended good.
5. The reconciliation check could never fail. It now compares the log against the engine's own counts.
6. "Duplicated work" counted rework handed to another agent. Duplication (concurrent attempts) and rework are now separate.
7. A diverged recording crashed replay instead of reporting the divergence.

It also flagged design-doc mismatches, now recorded in the doc: tie-breaking, the parts not modelled in M1 (diff audit, hidden checks, flaky tests), the unbounded queue, and how reverts work.

## After the decisions

Thomas made four decisions on 2026-12-08 (design doc section 20): the defect rate becomes a third dial; the baseline works like GitHub's merge queue, testing batches on top of those ahead with up to 8 at once; optimistic landing bisects with all 8 machines; and each agent may have at most 2 changes waiting to land. The pilot cell, rerun with those settings over 30 seeds:

| Setting | Batched good/hour | Optimistic good/hour | Optimistic main healthy |
|---|---|---|---|
| New defaults: defect 5%, cap 2 | 14.54 | 6.04 | 31.1% |
| Cap of 1 change waiting | 10.48 | 6.04 | 31.1% |
| No cap | 14.91 | 6.04 | 31.1% |
| Defect rate 1% | 17.37 | 15.97 | 79.9% |
| Defect rate 15% | 7.69 | 1.08 | 6.1% |

- **The realistic baseline is much stronger.** Testing 8 batches at once roughly doubles it: with the cap of 2 and 30 seeds, one batch at a time gives 7.27 good changes per hour and 8 at once gives 14.54. (M1's 6.12 had no cap and 10 seeds.) Its 95% interval is now 12.2% of the mean, inside the 20% bar.
- **The cap matters for the baseline but not for optimistic landing.** Optimistic landing lands every change at once, so agents never reach the cap; that's why its rows repeat. A cap of 1 costs the baseline about 28% against a cap of 2; removing the cap gains about 3% but raises conflicts from 13.2 to 17.2 per 100 changes, and wasted CI from 34% to 48%.
- **At a 1% defect rate the two are close** (17.37 against 15.97 in this cell, a 9% gap), so the defect rate dial will move the crossover. At 15%, optimistic landing barely functions.
- **In this cell, the baseline wins at every defect rate.** This cell has 15-minute tests and low overlap. Whether optimistic landing wins anywhere (research question 1) is for the M2 sweep, which varies test duration.

## Second review, after the decisions

A second agent reviewed the decision changes and found no bug that corrupts results: across 17 extreme configurations, every batch landed exactly the state it was tested on, submission order held, CI machine accounting stayed exact, and every run replayed byte for byte. It found one real problem: **never testing at all ties or beats the baseline when tests take 120 minutes** (with 16 agents, 2.93 against 2.26 good changes per hour, main healthy under 10% of the time). The model lets agents keep working at full speed on a broken main, so a broken main costs only through the health share. That is now an open question for Thomas, with a test marking it as a known failure. Smaller fixes: strategy defaults are now written into every recording, configs are validated, and the doc records that the baseline rejects changes conflicting with batches still ahead of it, as GitHub does.

## Decisions that were needed before M2 (now made)

These are in the design doc's open questions (section 18):

- **Defect rate:** make it a dial, or calibrate it, since it decides whether optimistic landing is stable.
- **CI usage:** how many machines each strategy may use at once.
- **Agents waiting:** whether agents should stop when their submitted work piles up. In the baseline, most submitted changes are still queued at the end of a run.
- **Primary metric:** the fixed version equals good changes per hour × main health share, close to the "healthy throughput" option rejected in section 9. Confirm it.
