# AXIS: from planning to engineering files

**Repository:** https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline  
**Commit:** `21bd64d0c3a8682c401755782d7f326dd1f31b17`  
**Stage 2 model:** `google-cloud/claude-opus-5-5`

The clearest result from my AXIS experiments was a file that had not changed. After thousands of tokens of planning and review, the agent still had the same 1,098-byte starter IFC model. The three initial measured trials scored **0.000**. A later pilot also scored **0.000**.

That changed how I looked at the problem. I had expected execution checkpoints and a fresh reviewer to help the agent finish its work. In these trials, they did not get it to construct the model.

This entry combines that failure study with the organizers' **unchanged Pi/Opus reference submission**. AXIS is my experimental approach; the Pi harness and its 29-task artifacts are the organizers' work. The reference manifest averages **0.491242**, a historical result rather than a new score for my entry.

**Qualification status:** the schema check passed and artifact validation accepted 28 of 29 task folders, with an older-dataset warning. The required full `kit check` has not passed: model-proxy configuration is missing, and the current execution environment cannot access Docker. Kaggle submission alone does not establish eligibility.

## 1. What failed, and what I changed

AXIS keeps a requirement ledger, gives the worker checkpoints, checks files, and asks a fresh reviewer to inspect the result. It allows one repair attempt. The idea was to catch the gap between describing a deliverable and actually producing it.

| Trial | Change being explored | Task reward | Input + output tokens | Agent time |
|---|---|---:|---:|---:|
| 005 | Structured finalization | 0.000 | 107,768 | 436 s |
| 006 | Execution checkpoints and phase budgets | 0.000 | 80,378 | 238 s |
| 007 | Keep the execution guard active when the ledger is invalid | 0.000 | 90,801 | 227 s |

All three used local `qwen3.5:4b` on `data-center-site-model`, at dataset revision `9ca4de831267dd81750f958c6c6c58df6407104b`. There was one attempt per configuration. These are exploratory comparisons, not repeated, controlled ablations.

Trial 005 left the starter IFC unchanged. Trial 006 exposed a bug in the harness: the execution guard depended on a valid planning ledger. A malformed ledger could therefore disable the safeguard that was supposed to keep the run moving. That trial also found the documented task-tool client but failed to use the tool.

I removed the ledger dependency for 007. The run made 38 task-tool calls: 21 executions and 17 reads. There was no write-file call, although executions could still have written files. The stronger evidence was the captured output: the starter was unchanged, and the grader reported `file:no_buildings`. The review stayed unknown; it never established success.

I then traced where the effort went. The site data was read six times, the IFC contract five times and the example IFC three times. Review consumed 39,358 tokens, or 43.3% of the total. The worker started without the planner's file observations. I built an [experimental handoff](https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline/tree/experiment/axis-evidence-handoff-20261201) that passes bounded source excerpts to the worker while keeping the reviewer independent. Its software suite now has 126 passes and two socket-dependent skips. Its effect on engineering scores is unmeasured, so it is not the submitted harness.

Qwen also powered the reviewer. The task reward came from file checks, without paid LLM judging. Earlier runs that failed in infrastructure are excluded from the table because they were not measured agent trials.

The lesson I can support is narrow: fixing this guard did not make this model construct the IFC within this budget. I cannot extend that result to every model or engineering task.

## 2. Following the IFC task

An IFC file is a structured building model: geometry and properties that another tool can inspect. A written explanation of the proposed site does not supply those objects.

For this task, I use the following reference workflow to examine the failure. It is reconstructed from the deliverable requirements; I have not had a licensed engineer validate this comparison.

| Step | What the work needs | What the AXIS evidence shows |
|---|---|---|
| Read the brief | Identify the site constraints, phases, units and required files | The agent inspected documents; that alone does not prove it understood every constraint |
| Build the model | Establish coordinates and create the required IFC geometry and metadata | The captured starter did not change in 005 or 007 |
| Reopen and inspect | Confirm that the native file contains buildings and usable geometry | The 007 grader found no buildings |
| Check the design | Validate dimensions, constraints and calculations, then revise | There was no usable model on which to demonstrate these checks |

I now separate three questions: did the agent deliver a changed file; does that file contain the right kind of objects; and is the design correct? A hash answers only the first. A reviewer needs inspectable work before it can answer the others.

Figure 1 shows both systems. The linked submission is the original Pi harness, which uses the evaluator's model configuration and the official task bridge for read, write, edit, bash and MCP actions. The AXIS loop is shown separately so its results are not confused with the reference artifacts.

![Figure 1: Submitted Pi/Opus architecture and separate AXIS experiment](https://www.googleapis.com/download/storage/v1/b/kaggle-user-content/o/inbox%2F27078772%2F627e0180d079a8c7dec8c68d301b049a%2Ffigure1_architecture.png?generation=1796119226740429&alt=media)

## 3. What the model comparison can tell me

The requested 29-task, two-model AXIS comparison is still missing. My local Qwen trials and the reference Opus run differ in both harness and task coverage, so comparing their scores would not isolate the model.

The full study remains planned: 29 tasks × two local models (`qwen3.5:4b` and `qwen3.5:9b`) × handoff enabled or disabled, for 116 runs. Both models belong to the same family, which limits the comparison.

Before that sweep, I started a four-configuration pilot. The first run, Qwen 4B with handoff disabled, completed on 1 December at 22:42 IST and scored **0.000** on `data-center-site-model`. It used 35 model requests, 214,389 input-plus-output tokens and 664 seconds of agent time. The captured 1,098-byte IFC was byte-for-byte identical to the starter; the grader reported `file:no_buildings`. Export produced no usable engineering deliverable. The runner stopped at that export failure, leaving the other three configurations unrun. This is one measured failure, not a completed paired comparison or a measurement of handoff benefit.

The pilot used a larger budget than trials 005–007: 40 model calls, 240,000 accounted tokens, 4,096 output tokens per call and one repair. I do not combine its runtime with those earlier comparisons. The study runner now preserves completed zero-score evaluations separately from export failures; an offline replay of the saved pilot verifies that correction. The temporary evaluation environment is still missing and must be restored in a persistent project directory before another run. The [dated progress record](https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline/blob/experiment/axis-evidence-handoff-20261201/docs/PROGRESS_2026-12-02.md) preserves the result and source hashes.

The organizers' public dev benchmark gives useful context. These are **their results**, averaged over three runs per pair:

| Model | Harness | Dev mean | Reported cost/task |
|---|---|---:|---:|
| Claude Opus 5.5 | Pi | 0.474 | $13.29 |
| Claude Opus 5.5 | Hermes | 0.526 | $17.17 |
| Gemini 4 Neon | Pi | 0.563 | ≈$8.78 |
| Gemini 4 Neon | Hermes | 0.599 | $13.01 |
| Gemini 4 Hydrogen | Pi | 0.502 | $3.82 |
| Gemini 4 Hydrogen | Hermes | 0.502 | $7.56 |

The apparent benefit of changing harness varies by model. That is a reason to test AXIS across families, not evidence that its checkpoint change generalizes. The public Pi/Opus mean of 0.474 and the template manifest mean of 0.491242 come from different run sets.

I have kept Opus as the submitted target. The competition allows artifacts generated with a local or personal-API model, followed by selecting a sponsored `model_api`, provided the local model and judge setup are disclosed. A model switch alone does not require regenerating those artifacts under that rule. My choice to retain the unchanged reference is a submission choice, not a restriction imposed by the rules.

## 4. Score and compute budget

The trials used a maximum of 20 model calls, 120,000 accounted tokens, 2,048 output tokens per call, one repair and a 25-minute harness watchdog. Build and grading time were outside that watchdog.

Figure 2 plots measured reward against tokens and agent runtime. Cached input is included in the token total; neither axis represents billed dollars.

![Figure 2: Three measured AXIS pilots against token and runtime budgets](https://www.googleapis.com/download/storage/v1/b/kaggle-user-content/o/inbox%2F27078772%2F42c57d17a1a7146b853be3d681c7fedb%2Ffigure2_score_vs_budget.png?generation=1796119245396107&alt=media)

Trial 006 used 25.4% fewer tokens and 45.4% less agent time than 005. Trial 007 used 13.0% more tokens than 006. All three still scored zero.

These points show the cost of failed attempts on one task. They are not a full-dev-set scaling study: the configurations changed, and I did not repeat each one at several budgets. There is no measured positive-score plateau or defensible estimate of remaining headroom yet. My next experiment would first require a valid native output, then compare fixed configurations at matched budgets and repeated seeds.

## 5. The 29-task reference and what remains open

The original template records 23 partial positive rewards, two rewards of 1.0, three zeros with usable exports, and one zero with no usable export.

![Figure 3: Historical 29-task Pi/Opus artifact and reward breakdown](https://www.googleapis.com/download/storage/v1/b/kaggle-user-content/o/inbox%2F27078772%2F2c83bc5a100211d06b53ecd6de5a179a%2Ffigure3_dev_failure_breakdown.png?generation=1796119264350348&alt=media)

The zero-reward tasks are `foundation-strategy`, `solar-witness-test-package`, `data-hall-mep-routing` and `data-hall-mep-routing-offset`. Artifact validation rejects only the first as empty. The other three show why a usable export is not enough. Their root causes cannot be established from the manifest alone.

At the linked commit, the public repository contains `submission.yaml`, `serve.py`, `harness.py`, the Apache-2.0 license and unpacked `artifacts/`. The artifacts occupy 25.4 MiB across 100 tracked files, including metadata and 39 native deliverables. There are no symlinks or Git LFS pointers. All 12 harness files listed in the manifest match their recorded Git blobs.

The attached evidence file records the three pilot measurements and source hashes, plus all 29 reference rewards. The main unfinished work is the full readiness check, the 29-task comparison with two models, repeated ablations, and a stronger engineering-workflow comparison. Those measurements are needed to establish whether AXIS helps.

Stage 2 uses organizer-supplied model access. The submitted harness must operate without external model servers, personal keys or web search. Final evaluation is performed by the organizers on 56 hidden tasks, three times each; the historical development score does not establish a prize ranking.

**Sources:** [PLE submission template](https://github.com/physical-engineerings-last-exam/submission-template#readme), including its unchanged-submission allowance; [the exact reference manifest](https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline/blob/21bd64d0c3a8682c401755782d7f326dd1f31b17/artifacts/manifest.json); [organizer dev benchmark](https://ple-bench.com/leaderboard?set=dev), accessed 1 December 2026; [competition requirements](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview); preserved official-runner records for AXIS trials 005–007. Benchmark credit: Han et al., [Physical-Engineering's Last Exam](https://arxiv.org/abs/2610.30537), 2026.
