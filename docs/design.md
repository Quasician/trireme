# Trireme: design doc

**Author:** Thomas
**Status:** Draft. Every section answered; rows marked "drafted by Claude; to review" still need a pass in my own words (M0)
**Started:** 2026-12-08
**Last updated:** 2026-12-08

Trireme is a benchmark and harness for measuring how well teams of coding agents work on one shared codebase: how fast they land changes, and how long the main branch stays healthy while they do.

---

## How to use this template

- Fill the sections in order. Sections 1 to 9 should be done before any code exists.
- Lines in blockquotes are prompts and questions from Claude. Delete each one as you answer it.
- Write your answers under **Your answer**. Short, specific answers beat long ones. A number, a diagram or a concrete example is better than a paragraph.
- If you don't know yet, write "Open" and add it to section 18. An honest open question is a better signal than a vague answer.
- Each section ends with a **Strong answer** note describing what a reviewer at senior level would look for.
- Write this yourself. The design reasoning is the part of the project you need to be able to defend line by line in an interview.

---

## 1. Summary

Coding agents now produce changes faster than merge queues can test them, and how to land concurrent changes while keeping main healthy is an open problem.

Trireme is a benchmark and harness that compares five landing strategies, including an adaptive strategy of my own, from 2 to 32 agents across a sweep of overlap rates and test durations, with every run recorded for exact replay and shown as a timeline.

Finding: to come. The prediction is that optimistic landing beats a batched merge queue only when tests are slow and overlap is low.

**Strong answer:** contains one number and no adjectives.

---

## 2. Problem and motivation

**Failures Trireme measures in version one**

| Failure | Layer | What happens |
|---------|-------|--------------|
| Merge conflicts | Merge | Two changes touch the same lines and can't both land as written |
| Semantic breakage | Build and tests | Changes merge cleanly but break the build or tests together |
| Duplicated work | Task claiming | Two agents solve the same task or build the same helper |
| Test contention | CI | Test runs queue up, or are spent on changes that are already stale |

**Smallest scenario**

1. Agent A is asked to add retry logic to `client.py`. It reads `utils.py`, which defines `fetch()`, and starts a long inference step.
2. Meanwhile Agent B renames `fetch()` to `fetch_json()` in `utils.py`, updates every existing caller, passes the tests and lands.
3. A finishes and adds a new call to `fetch()` in `client.py`. Git merges it with no conflict, because the two changes touched different lines.
4. Main is now broken: A's new call names a function that no longer exists. Until the next full test run catches it, every change tested on top of main fails for a reason that has nothing to do with it.

**Why the obvious fix isn't enough**

If the full test suite takes T minutes, a strict serial queue lands at most 60/T changes per hour: 4 an hour at 15 minutes, no matter how many agents are producing work.

Batching raises that ceiling, but one bad change fails the whole batch, and finding the culprit costs more test runs. The gain shrinks as the breakage rate rises.

Anthropic reports it could not make the industry-standard global lock on its merge queue work at its volume, and relies on testing after the merge instead.

**Why now**

Agents raised change volume by an order of magnitude in 2026. Anthropic's merged changes went from about 2,500 a day in May to over 30,000 in September and it moved off Git; OpenAI built Pando; GitHub rebuilt its Git storage for agent-scale pushes.

Those systems solve storage and transport. How to land many concurrent changes while keeping main healthy is still open: Anthropic's own write-up leaves the question of what CI means at that rate unanswered.

**Strong answer:** a reader who has never run more than one agent understands the problem from your concrete scenario alone.

---

## 3. Goals and non-goals

**Goals:**

1. **Strategy comparison (core goal).** Compare at least 3 coordination strategies on the same tasks, from 2 to 32 agents. The project is not worth doing without this one.
2. **Beat the baseline.** A strategy of my own beats the batched merge-queue baseline on the primary metric, using no more than 1.5 times its model tokens per good change.
3. **Reproducible runs.** Anyone can replay a published run exactly from its recording, with no model calls.
4. **Visual replay.** A viewer replays any run as a timeline of main's health, agent by agent.

If the project runs short, reproducible runs are dropped first; strategy comparison is never dropped.

**Non-goals:**

1. **Monorepo scale.** No real-world repository at the size of a large company's codebase.
2. **Model training.** No training or fine-tuning; models are used as they are.
3. **Production service.** Not a merge service other teams deploy and rely on.
4. **Malicious agents.** No hardening against agents that act adversarially.

**Strong answer:** the non-goals list is longer than the goals list, and each non-goal is something a reasonable person might have expected you to do.

---

## 4. Research questions and hypotheses

**Headline question:** Q1, the crossover point. It is the cheapest to answer well with my resources, because it depends mostly on workload settings that can be swept with scripted agents and confirmed with real-model runs, and its answer is a single map a reader understands at a glance.

Predictions recorded 2026-12-08, before any data.

| # | Question | Prediction | Why I expect it | What would falsify it |
|---|----------|------------|-----------------|-----------------------|
| 1 (headline) | At what overlap rate and test duration does an optimistic landing strategy start beating the batched merge queue? | Optimistic wins when tests are slow and overlap is low; the merge queue wins at high overlap whatever the test time. | Slow tests make the merge queue's ceiling bind. High overlap makes optimistic landing break main often, and the bisecting, reverting and re-landing eat the gain. | The merge queue still wins at low overlap with slow tests, or optimistic wins at high overlap. |
| 2 | As agents go from 2 to 32, how do landed changes per hour change under the merge-queue baseline and under my strategy? | The baseline levels off at its ceiling; mine keeps rising, sublinearly. | The merge queue is capped at roughly b × 60/T landed changes per hour for batches of b changes, however many agents produce work, so adding agents only lengthens the queue. My strategy lands changes that don't overlap in parallel, so its throughput keeps rising until overlap forces conflicts and rework. It rises sublinearly because the chance of overlap grows with the number of changes in flight. | Any of: my strategy stops rising before 8 agents; it rises but main is broken so often that net good changes per hour don't beat the baseline; it wins only by using more than 1.5 times the baseline's model tokens per good change. |
| 3 | Does giving agents a shared view of what others are working on (declared intents) reduce failures? | It cuts merge conflicts and duplicated work, but not semantic breakage. | Intents name tasks and files, so agents can avoid the same lines and the same tasks. Semantic breakage comes from dependencies across files that intents don't describe, as in the `fetch()` scenario in section 2. | Intents cut semantic breakage by a similar amount, or don't cut conflicts and duplicates at all. |

**Least interesting result:** run-to-run variation turns out larger than the differences between strategies. Milestone 1 measures that variation before anything else is built on it.

**Strong answer:** every prediction can turn out wrong, and you say what you would conclude if it did.

---

## 5. Prior work

Read these first. They are starting points found on 2026-12-08, not a complete survey, and you should search for more.

- Anthropic, "Redesigning source control at Anthropic": https://www.anthropic.com/research/redesigning-source-control
- GitHub, "Building Git infrastructure for agent-scale development": https://blog.github.com/engineering/architecture-optimization/building-git-infrastructure-for-agent-scale-development/
- OpenAI's Pando (find the original engineering post, "Scaling Git at OpenAI"; a summary is at https://devops.com/openai-kept-git-and-rebuilt-everything-behind-it)
- Agensh, scaling to 1,024 agents: https://arxiv.org/abs/2609.26781
- AgentRoom, concurrent agents in a CRDT-backed workspace: https://arxiv.org/pdf/2608.23740
- ATM, pre-write admission for multi-agent code synthesis: https://arxiv.org/pdf/2607.00041
- "Position: Multi-Agent Systems Should Prioritize Concurrency Control": https://arxiv.org/pdf/2608.18092
- "Towards a Science of Scaling Agent Systems": https://arxiv.org/abs/2512.08296
- AgenticFlict, a dataset of merge conflicts in agent pull requests: https://arxiv.org/pdf/2604.03551
- Google's Scion orchestration testbed: https://googlecloudplatform.github.io/scion/overview

**Closest work:** Anthropic's write-up on Scion. It describes landing about 30,000 agent changes a day, but as a production system rather than a measured comparison.

**How Trireme differs:** Trireme isolates the landing step, how concurrent agent changes reach a healthy main branch, and measures it as a controlled sweep over overlap rate and test duration, which none of these works isolate or vary.

**Foundation:** build on Google's Scion orchestration testbed (an unrelated project that shares the name with Anthropic's system) for running agents in containers, and add the coordination layer, landing engine, recorder, scorer and viewer. Section 12 records the trade-offs of this choice.

**Source table.** Drafted by Claude from the sources on 2026-12-08. Thomas to read each source and tick it when the row is checked.

| Source | What it shows | What it leaves open | How Trireme differs | Checked |
|--------|---------------|---------------------|---------------------|---------|
| Anthropic, Scion write-up | Moved the monorepo off Git; merges rose from about 2,500 to over 30,000 a day between May and September 2026. Gave up on a global merge-queue lock; relies on testing after the merge and agents fixing conflicts quickly. | Gives few mechanics for landing. Leaves open what CI means when changes merge during test runs. No measurements comparing landing strategies. | Measures the landing strategies Anthropic chose between, under controlled workloads. | [ ] |
| GitHub, agent-scale Git infrastructure | Rebuilding storage so thousands of agents can push to one repository: only the ref update needs agreement, storage is separated from compute. Pushes grew 4.9x in a year; PR merges nearly quadrupled and contend on one ref. | How ref updates are coordinated in the new design; benchmark method behind its 35x write-throughput claim. | Trireme sits above storage: given fast pushes, how should changes be landed and tested? | [ ] |
| OpenAI, Pando | A Git backend that keeps standard clients and orders updates per branch rather than globally, so pushes to different branches never contend. Agents wrote TLA+ and Lean specs of it. | No code or API published. Says nothing about how changes reach main once pushed. | Same as above: Pando solves transport and storage, Trireme studies landing. | [ ] |
| Agensh (Microsoft Research) | Up to 1,024 agents self-organize through a shared Git repo, a chat channel and a shared log. On pandoc, test pass rate rose from 33.89% with 1 agent to 55.06% with 1,024, with steeply falling gains per agent past 128. | Doesn't vary landing strategy or test cost; doesn't separate coordination failures from capability failures. | Holds the agents fixed and varies how changes land. | [ ] |
| AgentRoom | Concurrent agents in a CRDT-merged workspace with advisory file claims. Quality beat solo and naive parallel-merge baselines, but peaked at 2 agents and fell at 3 and 4. CRDT merges bytes but not meaning; incompatible signatures can both survive. | No landing or CI step. Why quality fell at 3 or more agents is left open. Hosted models without seeds, so no exact reproduction. | Adds a real landing step and CI, records runs for exact replay, and scales past 4 agents. | [ ] |
| ATM, pre-write admission | A broker checks declared read and write sets, line ranges and conflict keys before any shared write, then admits it in parallel, serializes it, or blocks it. | Doesn't replace Git merge or handle cross-branch coordination. Undeclared dependencies, and so semantic breakage, fall outside its guarantee. | Tests whether declared intents prevent semantic breakage (research question 3). ATM's own design says they don't fully. | [ ] |
| Position paper: concurrency control for multi-agent systems | Maps multi-agent failures onto stale reads, lost updates and other classical anomalies; recommends isolation levels, optimistic validation and validation at merge. | Has no experiments of its own. Explicitly asks for benchmarks that isolate concurrency failures from capability failures. | Trireme is one such benchmark. | [ ] |
| Towards a Science of Scaling Agent Systems (Google Research) | Across 180 configurations, multi-agent setups help on parallelizable tasks and hurt on sequential ones; coordination overhead grows with the number of agents. | Not about code or landing. | Applies the same question, when do more agents help, to landing code. | [ ] |
| AgenticFlict | 27.67% of 107,026 simulated agent PRs have textual merge conflicts; the rate rises with PR size from about 10% to a plateau near 33%. | Textual conflicts only; no semantic breakage; no human-PR baseline. | Useful for calibrating realistic overlap rates; Trireme measures semantic breakage too. | [ ] |
| Google's Scion testbed | Runs agents such as Claude Code and Gemini CLI as isolated containers locally or on Kubernetes, and lets models decide how to coordinate. | Not a benchmark; no landing strategies or measurements. | Trireme's foundation for running agents. | [ ] |

**Still to do (Thomas):** search for at least five more sources, and note anything that changes the plan. Notable from the draft: AgentRoom's peak at 2 agents is a warning for research question 2, and AgenticFlict gives a real-world anchor for the overlap rates to sweep.

**Strong answer:** you can name the closest existing work and state the gap precisely, and a skeptical reader agrees the gap is real.

---

## 6. System overview

**Diagram:**

```
Task generator ──► Task queue
                      │ claim
                      ▼
  Agents 1..N  (real: in Scion containers; scripted: in-process)
      │ propose change          ▲ read claims and intents
      ▼                         │
  Landing engine  ◄──────  Coordination board
  (strategy plug-in)       (claims, intents)
      │ test request   ▲ results
      ▼                │
  CI simulator (configurable test duration and flakiness)
      │ land / revert
      ▼
  Main branch (repository backend)

  Recorder: every model call, tool call and event
      └──► Recording ──► Scorer ──► Results
                    └──► Viewer
```

**Main interface:** the landing strategy. The merge queue, optimistic landing, the other strategies in section 8 and my own sit behind one interface, and swapping between them touches no other code.

**Model-blind components:** the landing engine, CI simulator, coordination board and scorer know nothing about models, so they behave identically for scripted and real agents.

**Repository state:** two backends behind one interface. A fast in-memory model of the repository serves scripted sweeps, which need thousands of cheap runs; real Git serves real-model runs, where agents edit actual files.

**Components** (table drafted by Claude from the decisions above; to review):

| Component | Owns | Inputs | Outputs | Does not know about |
|-----------|------|--------|---------|---------------------|
| Task generator | The workload: tasks, and which code each task touches | Workload config (task count, overlap rate, seed) | Tasks into the queue | Agents, strategies |
| Task queue | Which tasks are open, claimed or done | Tasks; claims from agents | Task assignments | How changes land |
| Agents | Their own working copy and reasoning | A task; the current main; the coordination board | Proposed changes; claims and intents | Other agents' working copies; the landing strategy's internals |
| Coordination board | Claims and declared intents | Claims and intents from agents | Current claims and intents to agents and the landing engine | Models; repository contents |
| Landing engine | The landing strategy, and the order changes reach main | Proposed changes; test results; board state | Test requests; land and revert operations | Models; how changes were produced |
| CI simulator | Test runs: duration, outcome, flakiness | Test requests (a change against a base) | Pass or fail after a simulated duration | Models; strategies |
| Repository backend | Main and its history | Land and revert operations | Current main; history | Who proposed what, or why |
| Recorder | The event log of a run | Every model call, tool call and system event | A recording | What the events mean |
| Scorer | Metric definitions | A recording | Metrics for the run | Models; live state |
| Viewer | Presentation | A recording; scores | The replay timeline | Live state |

**Life of one task** (draft):

1. The task generator creates a task that touches a set of files chosen to hit the configured overlap rate, and puts it in the queue.
2. An agent claims it, posting the claim and, under strategies that use them, its intent to the board.
3. The agent works on its own copy of main as it was when it started, and proposes a change.
4. The landing engine decides when and against which base to test it, and asks the CI simulator.
5. On a pass, the engine lands the change on main; under optimistic strategies, a later failure on main triggers a bisect and a revert.
6. Every step goes to the recorder. After the run, the scorer computes the metrics from the recording alone, and the viewer replays it.

**State and who may change it:** the task queue and board are changed by agents through claims and intents; main is changed only by the landing engine; the recording is append-only and written only by the recorder.

**Strong answer:** someone could build one component from your table without reading the rest of the doc.

---

## 7. Environment and tasks

**Codebase:** a generated synthetic repository for scripted sweeps, plus one small real open-source project for real-model runs. The synthetic repository gives full control over size, dependencies and tests; the real project checks that the results hold on code nobody designed for the benchmark.

**Tasks:** generated from templates, each with an automatic check. Templates include adding a function, renaming a function and its callers, and changing a signature. The same templates apply to the real project, with checks written for its code.

Example tasks (draft, to review):

| Difficulty | Task | Check |
|------------|------|-------|
| Easy | Add a function `retry_count()` to `config.py` returning a value from the config file | A test calls it and compares the value |
| Medium | Rename `fetch()` to `fetch_json()` and update every caller | No reference to `fetch()` remains; all tests pass |
| Hard | Add a `timeout` parameter to `fetch()` and thread it through every caller to the CLI flag | A test runs the CLI with the flag and checks the timeout reaches the request |

**Difficulty dials:** three. Overlap and test duration match the headline question; the defect rate was added after M1 showed it decides whether optimistic landing is stable.

| Dial | What it controls | Predicted effect of turning it up |
|------|------------------|-----------------------------------|
| Overlap rate | Share of concurrent tasks that touch the same files | Favours queued strategies: optimistic landing breaks main more often and pays for bisecting and reverting |
| Test duration | How long one CI run takes | Favours optimistic strategies: the merge queue's ceiling falls |
| Defect rate | Chance that a change is broken on its own, before any interaction with other changes. Three levels: 1%, 5% (the headline map) and 15% | Favours queued strategies: optimistic landing only works while breakage arrives more slowly than bisecting and reverting can clear it |

Held fixed in version one: dependency density, flaky-test rate, and each agent's cap of 2 changes waiting to land (an agent at its cap pauses until one lands or comes back). The cap is checked at 1 and with no cap in the pilot cell.

No clean real-world figure for the defect rate was found. One study of failed agent pull requests (Ehsani et al., MSR 2026) attributes 17% of failures to CI or test failures, with 71% of agent PRs merged, which suggests about 5% of agent PRs are closed for failing CI; that counts abandoned PRs, not breakage reaching a merge queue. Phase 2 measures Claude's real rate.

**Main is healthy** when the full test suite passes on main's current head. The scorer computes this from the recording; it is not taken from agents' own claims.

**Cheating:** two guards. Each task's check runs from hidden tests kept outside the agents' view, so an agent can't edit or special-case them. A diff audit in the scorer also flags any change that touches visible tests, test config or the checker, and flagged changes don't count as good.

**Training-data contamination:** generated tasks on a generated repository can't have been seen in training. The real project might have been, which matters little here, because the questions concern landing behaviour rather than whether an agent can solve a task.

**Strong answer:** you can state the difficulty dials (for example overlap rate, task size, test duration) and predict what turning each one does.

---

## 8. Coordination strategies under test

**Baseline:** a batched merge queue, like GitHub's: changes queue in order and are tested in small batches on top of main, and a failing batch is split to find the culprit. It is what a reasonable team uses today.

**My own strategy:** adaptive landing. It switches between queued and optimistic landing per area of the code, using the overlap and breakage rates it measures live. It follows directly from the headline result: if the crossover map says where each approach wins, a strategy that reads its position on the map as it runs should beat any fixed choice.

**Declared intents** are an on/off setting applied to every strategy, not a strategy of their own, so research question 3 is answered for each strategy.

Strategy table (mechanics and the win/lose columns drafted by Claude; to review):

| Strategy | Claiming work | Landing changes | On breakage | Classical analogue | Should win when | Should lose when |
|----------|---------------|-----------------|-------------|--------------------|-----------------|------------------|
| Batched merge queue (baseline), modelled on GitHub's | Claim a task from the queue | Queued in order in batches of 4; each batch is tested on top of main and every batch ahead of it, up to 8 batches at once (GitHub's build concurrency) | The head batch failing cancels the tests behind it, which go back in the queue; the failed batch is split in half and retested | Serial queue with batching and speculative pipelining | Tests are fast, overlap is high, or breakage is common | Tests are slow and breakage is rare: the pipeline of 8 batches limits it |
| Optimistic landing | Claim a task from the queue | Lands after a quick check; main is tested after the merge | Bisect main to the culprit, testing up to 8 points at once, and revert it | Optimistic concurrency control | Tests are slow and overlap is low | Overlap is high: main is often broken, and every change tested meanwhile is wasted |
| Dependency lanes | Claim a task from the queue | Changes to unrelated parts of the code land through separate parallel queues | As the baseline, within the lane | Partitioned locking, sharding | The code splits into independent areas | Changes cross areas often, or the dependency map is wrong |
| File locks | Lock every file before editing | Tested alone on main once done | Revert and release the locks | Pessimistic two-phase locking | Overlap is very high, so conflicts are costly | Overlap is moderate: agents spend most of their time waiting |
| Adaptive (mine) | Claim a task from the queue | Queued or optimistic per area, chosen from live overlap and breakage rates | Depends on the mode of that area | Adaptive concurrency control | Workloads mix calm and contested areas, or shift over a run | Rates swing faster than it can measure them, or switching has a cost it ignores |

**Fairness:** every strategy gets the same tasks, seeds, agents and models, the same number of agents, the same simulated test duration, and the same model budget. Only the landing strategy and the intents setting change between configurations.

**Changed after M1:** the baseline now works like GitHub's merge queue, which tests each group on top of the groups ahead of it, several at once. That makes it a speculative queue, so the separate speculative-queue strategy was dropped, leaving five. Every strategy may use all 8 CI machines; in M1 both used one. Like GitHub's queue, the baseline rejects a change that conflicts with a batch still ahead of it, even if that batch later fails; the change goes back for rework. In the pilot cell, about half the baseline's conflict rejections are of this kind, which is why its conflicts per 100 changes rose from 3.6 in M1 to 13.2.

**Cost note:** five strategies and three defect levels multiply the experiment grid by fifteen. Scripted sweeps can afford all of it; real-model runs may need to cover only the baseline, optimistic landing and adaptive. Section 14 decides.

**Strong answer:** for each strategy you can describe a workload where it should win and one where it should lose.

---

## 9. Metrics and scoring

**Primary metric:** good changes per hour. A change is good if it landed, passed its task's hidden check, was not flagged by the diff audit, and was never reverted. Every minute main is broken counts against the score, whatever broke it and whether or not it was reverted.

**Changed after the M1 review:** the first definition charged each reverted change for the time from its landing to its revert. The reviewer showed it could be gamed: a strategy that never tests and never reverts scored three times the baseline, because breakage that is never reverted cost nothing, and overlapping broken periods were charged more than once. A regression test now requires that such a strategy scores below the baseline.

**Cost:** runs go to completion, and model tokens per good change are reported next to the primary metric rather than fixed in advance. Tokens rather than dollars, so results compare fairly across Claude models and the local fallback.

Definitions (exact wording drafted by Claude; to review):

| Metric | Exact definition | Unit | Better | How it can be gamed, and the guard |
|--------|------------------|------|--------|------------------------------------|
| Good changes per hour (primary) | (G − P) ÷ H, where G is the number of good changes, H is the run's simulated hours, and P is the breakage penalty: the minutes main was broken during the run, each counted once and including breakage still open at the end, multiplied by the run's rate of good changes per minute. This equals good changes per hour × main health share. | changes/hour | Higher | Landing trivial changes: tasks are fixed by the workload, so there are none to choose. Landing untested changes: broken time costs in proportion, reverted or not; a regression test checks that never testing scores below the baseline in the pilot cell. The guard does not hold everywhere: with 120-minute tests, never testing roughly ties or beats the baseline (section 18). |
| Main health share | Share of simulated time during which main's full test suite passes | % | Higher | Landing nothing keeps main healthy: always read with the primary metric |
| Time to recover | Median minutes from main breaking to main healthy again. Breakage still open at the end counts at its length so far, which makes the median a lower bound; the open length is reported separately | minutes | Lower | Reverting everything instantly: caught by the primary metric, since reverted changes earn nothing |
| Wasted CI | All of a test's minutes if its base was already broken; otherwise its minutes shared equally across the changes it covers, with the share of changes that didn't end good counted as wasted | % of all test minutes | Lower | Running fewer tests: each task's hidden check still decides what counts as good |
| Tokens per good change | Total model tokens, input and output, ÷ G | tokens | Lower | Not applicable to scripted runs, which use none |
| Merge conflicts | Changes that hit a textual conflict when tested or landed | count per 100 changes | Lower | — |
| Semantic breakage | Changes that merged without conflict and weren't defective, but broke main when they landed, or failed CI alone and were rejected | count per 100 changes | Lower | — |
| Duplicated work | Tasks attempted by more than one agent at the same time | count per 100 tasks | Lower | — |
| Rework | Rejections and reverts, each sending a task back to be done again | count per 100 changes | Lower | — |

**Headline chart:** test duration on the horizontal axis, overlap rate on the vertical, each cell shaded by which strategy has the highest good changes per hour, with a contour where optimistic landing overtakes the merge queue. One map per defect level, with 5% as the headline.

**Robustness check:** the same map with only strategies that keep main healthy at least 90% of the time eligible to win, since many teams treat a healthy main as a requirement rather than something to trade. If the two maps agree, the result doesn't depend on the choice of metric.

**Strong answer:** the primary metric cannot be improved by an obviously bad strategy, and you show the check that proves it.

---

## 10. Experimental method

**Independent variables:**

- Landing strategy: the five in section 8
- Declared intents: on or off
- Number of agents: 2, 4, 8, 16, 32 for scripted runs; 2 to 8 for real-agent runs, as the monthly credits allow
- Overlap rate, test duration and defect rate: the three difficulty dials, swept as a grid
- Model: Claude, at two sizes (phase 2 real-agent runs only)

**Held fixed:** task templates, dependency density, flaky-test rate, the baseline's batch size (4) and build concurrency (8), optimistic landing's 8 parallel bisect probes, the cap of 2 changes waiting per agent, and the hardware the simulation runs on.

**Runs per configuration and why:** a pilot decides, and the M1 pilot settled on 30 seeds per configuration. The method: run 10 identical repeats of one configuration first, measure the spread, then choose the number of repeats so the 95% interval on good changes per hour is narrower than the smallest difference I'd claim. This is also the first test of the least interesting result in section 4: if the spread is larger than the differences between strategies, the project changes course before more is built.

**Smallest difference claimed:** 20% in good changes per hour between two strategies. Anything smaller is reported as no clear difference.

**Uncertainty:** every number is reported with a 95% interval across repeats (bootstrap over runs), never as a single run.

**Models:** Claude at two sizes: a smaller model for most runs and a larger one for the headline configurations, paid from my Max plan's monthly API credits (section 14). A result that holds at both sizes is less likely to be a quirk of one model. When a new Claude model comes out, the scripted sweeps are unaffected and the real-agent runs are repeated for the headline configurations only.

**Threats to validity and what I do about each** (drafted by Claude; to review):

| Threat | Response |
|--------|----------|
| Synthetic tasks behave unlike real work | Confirm the headline configurations on the real project |
| Scripted agents behave unlike model agents | Calibrate scripted agents' overlap and breakage rates against real-model runs, and report both |
| Results at 32 agents may not hold at hundreds | Stated as a limit in the write-up; not claimed |
| My tuning favours my own strategy | Tune the adaptive strategy on separate seeds and workloads, freeze its settings, then evaluate on fresh seeds |
| Model nondeterminism | Repeats with intervals; every run is recorded so any result can be replayed exactly |

**Fixed before the first real-model run:** the predictions in section 4, the metric definitions in section 9, the smallest difference claimed, and the analysis plan above. Changes after that point go in the decision log with a reason.

**Strong answer:** a reviewer cannot find an easy alternative explanation for your headline result that you have not already addressed.

---

## 11. Determinism, recording and replay

**What gets recorded:** every model request and response, with its latency, captured by a recording proxy that each agent's model API address points at. This works with any agent CLI in Google's Scion without changing the agent. The recorder also logs every tool call, claim, intent, test request and result, land and revert, each stamped with virtual time and the run's seeds.

**What replay gives:** by milestone 1, an exact re-run with no model calls. Branching, changing one decision mid-run such as the landing strategy and continuing with live model calls from that point, follows in phase 2, once exact re-run is proven with real agents.

**Time:** a virtual clock everywhere. Model calls take their recorded latency and tests take their configured duration in virtual time, so replay is exact and runs with scripted and real agents are directly comparable.

**Sources of nondeterminism and their control** (drafted by Claude; to review):

| Source | Control |
|--------|---------|
| Model sampling | Responses come from the recording on replay; live runs are repeated and reported with intervals |
| Wall-clock time | Nothing reads the real clock; everything runs on the virtual clock |
| Real agents running concurrently in real time | The proxy holds each model request until the scheduler releases it in virtual-time order, so the order of events doesn't depend on which container happened to be faster |
| Ordering in my own code | One scheduler owns the event order; events at the same virtual time run in the order they were scheduled, which is deterministic |
| File system and containers | Fresh container and repository for each run from a fixed image and seed; agents' tool outputs recorded |

**Proof that replay is faithful:** replay each recorded run once and require the new event log to match the original byte for byte, and the scores computed from the replay to equal the original scores.

**How a revert works:** a revert removes the change from every earlier state of main as well as the current one. A later change built on it can then break, and the bisect relies on this: it judges each earlier prefix of main without the culprits already found.

**Main technical risk:** off-the-shelf agent CLIs run in real time and keep their own conversation state. Making them obey a virtual clock, and resuming them from a branch point, depends on the proxy and scheduler above working. Section 13 treats this as the riskiest assumption.

**Recording size:** about 120 KB per 8-hour run with 8 scripted agents (measured in M1).

**Strong answer:** you can explain how a recorded run with real model calls is replayed bit-for-bit with none.

---

## 12. Alternatives considered

| Decision | Options | Choice | Why | What would change my mind |
|----------|---------|--------|-----|---------------------------|
| Codebase | Synthetic; real project; both | Synthetic for sweeps, one small real project for model runs | Control for the sweeps, realism for the confirmation | Results on the real project disagreeing with the synthetic ones |
| Time | Real time; virtual clock; mixed | Virtual clock everywhere | Exact replay, and scripted and real runs on one scale | The proxy can't hold real agents to virtual-time order reliably |
| Running agents | Own runner; Google's Scion; Agensh | Google's Scion, with agent CLIs in containers | Real agents (Claude Code, Gemini CLI) in isolated containers, both providers supported | Agent CLIs can't be replayed or resumed deterministically |
| Repository state | Real Git always; in-memory model; Git server | Two backends: in-memory for scripted sweeps, real Git for model runs | Thousands of cheap scripted runs | The conformance test below finds the backends disagreeing |
| Language | Python; Rust; Go; TypeScript | Rust for the scheduler and recording proxy; Python for the rest; TypeScript viewer | Rust where determinism and concurrency correctness matter most and where agent-runtime roles look; Python where lab evaluation teams read; TypeScript as in Praxis and Arete | Rust slowing milestone 1 past its estimate |
| Compute | PC; cloud; both | My own PC only, in Docker under WSL2 | No cloud bill beyond model calls | Real-model runs too slow or too large for the PC |
| Baseline | Strict serial queue; one batch at a time; GitHub-style queue testing batches speculatively, several at once | GitHub-style queue | What teams actually use; the other two would be strawmen | — |
| Recording model calls | Agent SDK hooks; recording proxy | Recording proxy | Works with any agent CLI unchanged | — |

**The strongest case for my own agent runner instead of Google's Scion** (drafted by Claude; to review):

A thin runner I own, a loop calling the model API with a handful of tools, would be deterministic by construction. There is no CLI holding hidden state, no container to start, and any run can resume from any step because I control the context. That removes the riskiest assumption in section 11 entirely, costs a few hundred lines, and cuts startup time on every run. Off-the-shelf CLIs also change between versions, which threatens reproducibility.

Why I still chose Scion: the result is more credible if the agents are the ones people actually use. A homemade runner invites the objection that its agents coordinate worse, or better, than Claude Code or Gemini CLI would. If the risk in section 11 proves fatal, the fallback is the thin runner.

**The strongest case for real Git in every run** (drafted by Claude; to review):

One backend means one set of semantics. An in-memory model of a repository can diverge from Git in exactly the cases that matter, such as merge behaviour and rename detection, and every scripted result then carries a caveat. Real Git on a RAM disk may be fast enough for thousands of runs anyway, and keeping two backends in agreement is a permanent tax.

Why I still chose two backends: the headline sweep needs thousands of runs. To answer the objection, a conformance test runs the same scripted workloads on both backends and requires identical outcomes. If it ever fails, the in-memory backend is fixed or dropped.

**Strong answer:** a reader who disagrees with a choice can see that you understood their position.

---

## 13. Failure modes and risks

Likelihood, warning and response drafted by Claude; to review.

| Risk | Likelihood | Impact | Early warning | Response |
|------|------------|--------|---------------|----------|
| Virtual clock fails: agent CLIs in Scion can't be held to virtual-time order, or replayed exactly | Medium | High: exact replay and fair comparison both depend on it | The clock spike below fails to replay two agents byte for byte | Fall back to the thin agent runner from section 12, which is deterministic by construction |
| All noise: run-to-run spread is larger than the differences between strategies | Medium | High: no result to claim | The noise pilot's 95% interval is wider than 20% of good changes per hour | Increase repeats if affordable; otherwise lean on scripted sweeps, where noise is controlled, and report real-model runs as a smaller confirmation |

**First experiment: the clock spike.** A few days proving the recording proxy can hold two Claude Code agents to virtual-time order, and that a recorded run replays byte for byte. Everything in phase 2 depends on it, so it opens phase 2. In phase 1, the first experiment is the noise pilot: ten scripted runs of one configuration with different workload seeds, to check that differences between strategies are larger than the spread.

**Strong answer:** the riskiest assumption is tested in milestone 1, not milestone 3.

---

## 14. Budget and cost model

**Money:** nothing beyond my existing Max subscription.

- **Phase 1** uses only scripted agents, which make no model calls.
- **Phase 2** runs real agents as Claude Code in headless mode (`claude -p`) with an API key from the Console organization linked to my Max plan. Max includes $100 of API credits a month, which cover `claude -p` and the Agent SDK when run with that key, and never touch my plan's usage limits. The recording proxy sits between Claude Code and the API.
- **Fallback:** for long sweeps or high agent counts that the monthly credits can't cover, Claude Code pointed at an open-weight coding model served by Ollama on my RTX 5080, through the same proxy.
- **Enforcement:** the credits stop API requests when they run out unless extra credits or auto-reload are set up in the Console, and I won't set up either. The recording proxy also refuses calls once a run's token budget is spent, so one run can't drain the month.
- **Credits don't roll over**, so phase 2 runs are planned month by month to use each month's $100.

**What this means for validity:** real-agent results describe Claude, a frontier model, which is what lab reviewers care about and what research question 3 needs. Runs on the local fallback are reported separately as describing that model.

**Cost model for phase 2** (inputs measured in the clock spike):

Dollars for the grid = configurations × repeats × agents × tasks per agent × calls per task × (input tokens × input price + output tokens × output price)

The grid is sized to fit $100 per month, using a smaller Claude model for most runs and a larger one for the headline configurations.

**Time:** 14 hours a week.

- **Phase 1, 3 weeks (about 42 hours):** scripted simulator with the in-memory backend, the strategies, the headline crossover map, the viewer and a draft write-up.
- **Phase 2, after:** the clock spike, the Rust scheduler and proxy, Google's Scion, real-agent runs on Claude, and research question 3.

**Strong answer:** the estimate is a formula with stated inputs, and there is an enforced spending cap.

---

## 15. Viewer and demo

**Sketch:**

```
HOME: crossover map
  x = test duration, y = overlap rate
  each cell shaded by the winning strategy
  contour where optimistic overtakes the queue
  click a cell ->

RUN: timeline
  top bar: main  ████ healthy ░░ broken
  one lane per agent: task bars, claims
  markers: ✕ conflict  ↺ revert  ⚑ land
  scrubber + play, speed control
  side panel: the selected event's details
```

**Ten-second question:** which strategy wins for which workloads. The map answers it before anyone clicks.

**Demo script:**

```
0:00  The problem in one line: agents now write
      changes faster than merge queues can test them.
0:15  The map. Point at the contour: left of it,
      the queue wins; right of it, optimistic landing.
0:40  Click a cell on the right. Play the run:
      eight agents, changes landing in parallel.
1:00  Main goes red: the fetch() rename.
      Watch the bisect find it and the revert land.
1:25  Same cell, adaptive strategy: it noticed
      the hot area and queued it. Main stays green.
1:45  The number: good changes per hour vs baseline.
2:00  End on the map.
```

**Features beyond the demo:** all of these stay in scope.

| Feature | Phase |
|---------|-------|
| Side-by-side runs: two strategies on the same cell, played in step | 1 |
| Animation polish | 1 |
| Live view of a run in progress | 2 |
| Agent reasoning text in the side panel | 2 (scripted agents have no reasoning to show) |

**Strong answer:** the demo makes the headline result visible without you narrating it.

---

## 16. Milestones

**Phase 1: 3 weeks, about 42 hours**

| Milestone | Scope | Exit criterion | Estimate | Demonstrable result |
|-----------|-------|----------------|----------|---------------------|
| M0 | This doc filled in and reviewed | Every section answered, open questions listed | This week | The design doc |
| M1 | Scripted core: in-memory repository, task generator, CI simulator, virtual clock, recorder, scorer; the baseline and optimistic landing | One cell of the grid runs end to end over 10 seeds; replay matches the original log byte for byte; noise pilot done | Week 1 | Good changes per hour for two strategies in one cell, with intervals |
| M2 | All five strategies, including adaptive; the full grid sweep over three dials | Crossover map with 95% intervals | Week 2 | The headline map |
| M3 | Viewer: map, run timeline, side-by-side runs, polish; draft write-up | The two-minute demo runs | Week 3 | The demo |

Deliberately faked in phase 1: the agents (scripted), the repository (in-memory), and CI (simulated durations).

**Phase 2: after the 3 weeks**

| Milestone | Scope | Exit criterion |
|-----------|-------|----------------|
| M4 | Clock spike: two Claude Code agents, running on the API key, through the recording proxy | Two real agents held to virtual-time order, and their run replayed byte for byte |
| M5 | Rust scheduler and proxy; Google's Scion; real Git backend and conformance test; real-agent runs on Claude at 2 to 8 agents; the intents study; branching replay; live view; agent reasoning text | Headline configurations confirmed with real agents; research question 3 answered |
| M6 | Final write-up and publication | Published write-up and public repository, after the policy checklist in section 19 |

**If behind at the end of week 2:** the draft write-up slips past week 3; the map and the demo come first.

**Strong answer:** milestone 1 is embarrassingly small and still produces a number.

---

## 17. Division of work: you and the agents

Most of the code will be written by agents. This section decides where your own understanding has to be complete.

**Written by hand:** the adaptive strategy, my own contribution, so the central claim of the project is mine in every detail.

**Reviewed line by line:** none. Agent-written code is checked through the three mechanisms below rather than by reading it.

**Checks beyond "the tests pass":**

- **Invariant checks on every run.** Examples (drafted by Claude; to review): only the landing engine changes main; no change lands with a textual conflict; every landing names its evidence, either a passed test that contains it or the strategy's declared conflict-only check (optimistic landing lands before testing, so "no change lands untested" can't hold for it); every revert names a landed change and the failed tests that found it; virtual time never goes backwards; the scorer's totals reconcile with the event log.
- **Replay comparison.** Every run is replayed and must match the original byte for byte, with identical scores.
- **Second-agent review.** A separate agent reviews each change against this design doc before it merges.

| Area | Written by | Reviewed how | How correctness is checked |
|------|------------|--------------|----------------------------|
| Adaptive strategy | Me | — | Invariants, replay, unit tests |
| Scorer | Agents | Second-agent review | Invariants: totals reconcile with the event log; hand-computed scores for a few tiny runs |
| Scheduler and virtual clock | Agents | Second-agent review | Invariants on time order; replay byte for byte |
| Landing strategies other than mine | Agents | Second-agent review | Invariants on landing; replay |
| Recorder and replay | Agents | Second-agent review | Replay comparison itself |
| Viewer, scaffolding, glue | Agents | Second-agent review | The demo runs; viewer reads only recordings |

**Build log:** a dated `docs/build-log.md` in the repository, public with the project. Each entry notes what I asked agents to do, what went wrong, and what that says about coordinating agents.

**Known risk of this split:** interviewers will probe how the numbers are computed, and the scorer is on the result-producing path but not read by me. Section 18 lists this as an open question.

**Strong answer:** there is no part of the result-producing path that you could not explain or rewrite yourself.

---

## 18. Open questions

| Question | How it gets answered | Needed by |
|----------|----------------------|-----------|
| Rows and text marked "drafted by Claude; to review" | Read each, rewrite in my own words, or replace | M0 |
| Is the source table accurate? | Read each source and tick its row; find at least five more sources | M0 |
| Never testing at all ties or beats the baseline when tests take 120 minutes (e.g. 2.93 against 2.26 good changes per hour with 16 agents), with main healthy under 10% of the time. The model charges a broken main only through the health share; agents keep working at full speed on a broken base, which real teams can't. Options: (A) model the cost, e.g. agents can't verify their work while main is broken and must wait or redo it; (B) make the 90% health floor the rule rather than a robustness check; (C) keep the metric and scope the claim. Claude recommends A, as the most realistic | Decide before the M2 sweep | M2 |
| The "base already broken" part of wasted CI never applies to the M1 strategies, which only test on bases they know are healthy. Keep it? | Revisit with real agents; in the GitHub-style queue, cancelled tests now count as wasted instead | M2 |
| Should I read the scorer after all, given every number passes through it? | It came out at about 150 lines; decide before M2 | M2 |
| What batch size should the baseline use? It uses 4, with up to 8 batches in flight; with one batch in flight, size 8 raised throughput by about 14% | Check GitHub merge queue defaults, then test sensitivity in the sweep | M2 |
| Which two Claude models, and how many runs fit in $100 a month? | Measure tokens per run in the clock spike, then size the grid | M4 |
| Can I set a spend limit on the linked Console organization as a backstop? | Check the Console once the organization is linked | M4 |
| Does Google's Scion run on my PC under WSL2? | Install it during the clock spike | M4 |
| Which real open-source project for phase 2? | Shortlist small Python projects with fast test suites | M5 |
| What does my employer's policy require before publishing? | Look up the process; follow it | Before M6 |

---

## 19. Publishing and policy checklist

- [ ] Checked my employer's policy on personal and open-source projects, and followed its process before making anything public
- [ ] Confirmed nothing here draws on confidential or proprietary information from my job
- [ ] Used only personal equipment, accounts and time
- [x] Chosen a licence: MIT
- [ ] No keys, tokens or personal data in the repository or in recordings
- [x] Decided whether the repository is public, and when: private until the policy check is done, then public for the write-up

**Notes:** the repository was created public on 2026-12-08 and is to be switched to private until the policy check is done.

---

## 20. Decision log

Add a dated line each time a decision in this doc changes, with the reason.

| Date | Decision | Reason |
|------|----------|--------|
| 2026-12-08 | Started the design doc | |
| 2026-12-08 | Headline question: the crossover point | Cheapest to answer well with my resources; one map a reader understands at a glance |
| 2026-12-08 | Baseline: batched merge queue, not a strict serial queue | A serial queue would be a strawman; teams use batched queues |
| 2026-12-08 | Build on Google's Scion for running agents | Real agents rather than a homemade runner; fallback is a thin runner of my own |
| 2026-12-08 | Rust for the scheduler and proxy, Python elsewhere, TypeScript viewer | Rust where determinism matters most; Python for lab readers |
| 2026-12-08 | $0 budget: scripted agents, then a local model | Keep the project free |
| 2026-12-08 | Two phases: scripted result in 3 weeks, real agents after | 42 hours can't hold the full plan |
| 2026-12-08 | Cost measured in tokens, not dollars | Compares fairly across models |
| 2026-12-08 | Real agents run on Claude via my Max plan's $100 monthly API credits; local model becomes the fallback | Frontier-model results at no extra cost |
| 2026-12-08 | Branching replay moved to phase 2 | Exact re-run first |
| 2026-12-08 | Hidden tests added to the diff audit | An audit flags cheating but doesn't prevent it |
| 2026-12-08 | Licence: MIT; repository private until the policy check | |
| 2026-12-08 | M1 built in Python; Rust stays in phase 2 | The scheduler that needs Rust is the one holding real agents to virtual time |
| 2026-12-08 | Fixed in M1: defect rate 5%, 8 CI machines, baseline batch size 4, rework at half the original work time | Starting values; the defect rate and CI usage are now open questions |
| 2026-12-08 | Semantic breakage counted by an oracle at submission: would the change break main as it stood then | The scorer needs ground truth it can read from the recording |
| 2026-12-08 | Optimistic landing gained a parallel_probes option (default 1, as designed) | M1 showed serial bisecting is slow; the option lets M2 test the alternative |
| 2026-12-08 | Repeats for scripted runs: 30 seeds per configuration | M1 pilot: about 25 seeds needed to clear the 20% bar |
| 2026-12-08 | Primary metric charges each broken minute once, including breakage never reverted (section 9) | M1 review: the first definition let a never-testing strategy beat the baseline |
| 2026-12-08 | Time to recover counts breakage still open at the end; semantic breakage counted at landing; wasted CI shared across a test's changes; duplicated work means concurrent attempts, and rework is reported separately | M1 review found each original measure misleading |
| 2026-12-08 | Not modelled in M1: the diff audit (scripted agents never touch tests), hidden checks (a change's check is its defect flag), flaky tests | They arrive with real agents in phase 2 |
| 2026-12-08 | Agents never wait for their changes to land, so the queue can grow without limit | A workload choice to revisit: real agents may wait, or a team may cap work in progress |
| 2026-12-08 | Defect rate becomes a third dial at 1%, 5% and 15%, with 5% for the headline map | M1: it decides whether optimistic landing is stable; no clean real-world figure exists |
| 2026-12-08 | Baseline modelled on GitHub's merge queue: batches tested on top of those ahead, up to 8 at once; the separate speculative queue dropped | GitHub's queue already works this way; the M1 baseline was weaker than what teams use |
| 2026-12-08 | Every strategy may use all 8 CI machines; optimistic landing bisects 8 points at once | Same capacity for all, used as a real implementation would |
| 2026-12-08 | Each agent may have at most 2 changes waiting to land, checked at 1 and with no cap | Real backlogs grow, but not forever; with no cap, results measured backlog size rather than landing |
| 2026-12-08 | Primary metric confirmed; a map restricted to strategies keeping main healthy 90% of the time is added as a robustness check | Keeps one number for the map while testing whether the result depends on the metric |

---

## 21. Results and write-up outline

_Fill in after milestone 2._

> What is the headline finding, in one sentence with a number?
> Which predictions from section 4 were right, and which were wrong? What did you learn from the wrong ones?
> What are the limits of the result? Where should a reader not generalise?
> What would you do differently if you started again?
> What is the next question this work opens?

**Your answer:**
