# AXIS-PLE evaluation protocol

Historical plan from 30 November. The current paired handoff experiment and its execution status are documented in README.md and run_study.py. This file does not certify the new candidate.

Updated 30 November 2026. No benchmark run or score has been recorded.

## Hypothesis

Explicit deliverable requirements, independent file validation, and verification
that fails closed on missing evidence will reduce premature completion. Bounded
repair should improve the score per model call. These are hypotheses, not results.

## Freeze before running

Record the source commit, PLE kit commit, dataset revision, model identity, judge
identity, declared call/token/time limits, and actual hardware. Keep task data and
credentials outside this repository. Use the official runner to produce artifacts;
do not edit its manifest or copy baseline outputs into this entry.

Initial Stage 2 target: `google-cloud/claude-opus-5-5`. This is provisional,
not a measured model selection. For the first free local pilot, use the existing
`qwen3.5:4b` weights only after confirming ordinary and streamed tool calling.
Keep the local-model configuration in a separate experimental checkout. Select a
second local model after the same compatibility check and compare identical task
sets, harness source and budgets. A comparison across model families is preferable.

The current Kaggle Overview explicitly permits local or personal-API development
models and a different sponsored Stage 2 target, provided the writeup discloses the
actual model and judge used for development artifacts. This differs from the
older statement in `google-research/ple/docs/rules.md` that the artifact model must
match the submitted model. Recheck current competition requirements and run the
official validators before submission; never edit artifact provenance to hide the
development model. No paid evaluation budget is currently authorized.

## Pilot (selected from task metadata, before observing solutions)

| Task | Purpose | Grading |
| --- | --- | --- |
| frame-extension-method | Deliverable package and construction constraints | Checks |
| data-center-site-model | CAD/IFC geometry and format handling | Checks |
| footing-settlement-verification | Civil calculations and document workflow | Rubric |
| solar-supplemental-review | Electrical evidence and tool-backed review | Rubric |

This pilot omits structural-only tasks and cannot establish full-domain quality.
Expand to all 29 development tasks for the cross-model comparison.

## Experiments

1. Official unchanged `plan-verify` baseline on the pilot, with attribution.
2. AXIS on the same tasks/model/time and call budgets.
3. Ablation: AXIS without deterministic file checks, retaining identical model
   prompts where possible. Freeze configuration before the comparison.
4. Full 29-task runs on at least two compatible local models, one task at a time
   initially. Use paid models only after a concrete spending limit is approved.
5. Budget scaling with predeclared call limits 20, 40, and 80 on the pilot.
   Do not infer scaling from different task subsets.

For any ablation, disclose changes that cannot be held constant. A result with
one run is a noisy observation; repeated trials are needed before a strong claim.

## Metrics and honesty rules

- Report evaluated-task mean AND official 29-task mean. Missing tasks count as
  zero only in the explicitly labelled official-denominator calculation.
- A not-run task has no observed outcome. Do not label it an engineering failure.
- Report provider token usage, cached tokens, runtime, retries, and actual billed
  cost when known. Do not turn token counts into dollar claims without prices.
- Separate programmatic checks from LLM-judge results. Disclose local judge/model
  substitutions and leave ungraded results ungraded.
- Failure taxonomy: input extraction, drawing interpretation, units, governing
  requirements, calculation, tool execution, file validity, early termination,
  budget exhaustion, and unknown. Categorize only after inspecting evidence.
- Numerical and structural file validity is not professional engineering approval.
- Never use hidden test information, verifier implementation, or baked-in task
  answers to guide the runtime harness.

## Required writeup evidence

The final Kaggle writeup is at most 2,000 words and covers insight/failure analysis,
engineering reasoning, cross-model generalizability, efficiency/scaling, and
clarity. Include a media cover plus architecture, score-versus-cost, and dev-task
failure figures. No score or failure chart will be created until actual data exists.

Use one detailed task walk-through against an engineer's workflow. Do not claim a
licensed engineer reviewed our work unless a licensed reviewer actually did.

## Commands (from a separately installed official PLE kit)

```bash
uv run python -m kit validate ../axis-ple
uv run python -m kit check ../axis-ple --env-file ../local.env
uv run python eval/run.py ../axis-ple --trials 1 --tasks frame-extension-method,data-center-site-model,footing-settlement-verification,solar-supplemental-review --env-file ../local.env
uv run python eval/run.py ../axis-ple --trials 1 --env-file ../local.env
uv run python -m kit artifacts ../axis-ple
```

`--trials 1` means one concurrent task, not one repeated experiment. The official
runner handles its own evaluator-fault retries. Archive each run separately; use
separate experimental checkouts to avoid overwriting the chosen artifacts.

After the winning local configuration is chosen, run its actual artifacts, commit
source and artifacts together, re-run `kit check`, and require its `ready to submit`
message. Put the final 40-character SHA at the top of the Kaggle writeup and add
the repository under Project Links. An unsubmitted draft is not an entry.

## Sources

- https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview
- https://www.kaggle.com/competitions/physical-engineerings-last-exam/rules
- https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2
- https://huggingface.co/datasets/google/physical-engineerings-last-exam

Kaggle was read in the signed-in account on 30 November. Rules were already
accepted; no writeup existed. Deadline: 6 January 2027, 05:29 IST.
The signed-in Hugging Face dataset page also confirmed access granted on
30 November; the displayed dataset revision was
`9ca4de831267dd81750f958c6c6c58df6407104b`. Dataset access in the browser is
distinct from CLI authentication. The task dataset has not been downloaded into
this work directory, and the Work session cannot access the local Docker daemon.
