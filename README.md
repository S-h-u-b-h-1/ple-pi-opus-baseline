# AXIS: planner-to-worker evidence handoff

## Artifact-first candidate — 5 December 2026

This branch now has a **separate sponsored-model entry** (`submission.yaml` runs `serve.py` on `google-cloud/claude-opus-5-5`). The existing Kaggle submission still points to the organizer reference commit, not this candidate. The candidate has not completed an official kit check or a 29-task dev evaluation. See [the recovery and measurement record](docs/RECOVERY_2026-12-05.md). The local Ollama pilots are development evidence only.

New checks reject an unchanged existing deliverable, inventory output directories, reconcile exact absolute or task-relative output paths, and select a discipline-specific review checklist. A bounded `unit_calculate` tool evaluates sourced quantities with dimensional checks; the equation and input values still need independent engineering review. The `write_ifc` tool creates native IFC4 extruded solids from a source-derived layout, then `inspect_ifc` independently reads the serialized project, buildings, footprint areas and storeys. This subset check is not a tessellator or task grader. The [infrastructure and IFC checkpoint](docs/INFRA_IFC_2026-12-05.md) records the official kit checks and remaining access blockers. Run the local synthetic suite with `EXECUTION_GUARD=0 python -m unittest discover -s tests -q`; the entry enables the guard in `submission.yaml`. Use `python audit_dev_run.py <kit-run>/results.json --dev-set <kit>/eval/dev_set.yaml --artifacts <entry>/artifacts` to inspect an actual dev run without promoting a partial score to a full result.

An experimental branch for Shubhaang Kataruka's PLE entry. **This branch is not the submitted harness.** The Kaggle entry still points to the unchanged organizer Pi/Opus reference at `21bd64d0c3a8682c401755782d7f326dd1f31b17`.

The candidate is based on the measured AXIS pilot source `d03f7d3b9622c335b3126ab5097cdfd70fb3b9ba`. After the Harbor path fix, the first paired configuration completed one engineering task on 1 December 2026: **0.000 reward in 664 seconds**, with the starter IFC unchanged. The remaining three configurations did not run. On 2 December, the temporary kit and service setup directory was found missing. See the [verified progress record](docs/PROGRESS_2026-12-02.md). Software validation after the accounting fix: **126 passed, 2 skipped** out of 128 tests. A replay of the saved pilot result now records its measured zero separately from the refused artifact export; no new engineering evaluation was run.

## Why this experiment exists

Pilot 007 scored zero and left the 1,098-byte starter IFC unchanged. Its trace shows:

| Phase | Model requests | Accounted tokens |
|---|---:|---:|
| Planning | 3 | 14,075 |
| Initial work | 5 | 24,962 |
| First review | 4 | 24,060 |
| Repair | 3 | 12,406 |
| Second review | 3 | 15,298 |

Review used **39,358 tokens, 43.3% of the total**, despite the missing geometry. The agent read the site data six times, the IFC contract five times and the example IFC three times. These counts come from the old trace; they are not estimated savings.

The planner's tool observations were discarded when the worker conversation started. This candidate passes bounded excerpts of successful planner file reads to the worker. It labels them as earlier, potentially stale source data, excludes known output files, and leaves the independent reviewer unchanged. The default is disabled; `EVIDENCE_HANDOFF=1` enables it.

This is a testable hypothesis, not a demonstrated performance improvement. Excerpts may omit relevant information, add prompt cost, or become stale. The worker must still read omitted or changed evidence. Independent checks and limits remain in place.

## What was verified

Five regression tests cover transfer despite a malformed ledger, unchanged behavior when disabled, exclusion of output snapshots, failed-read rejection and bounded excerpts. Two failed on the original implementation and passed after the change. Five further tests cover the paired study and accurate handling of missing grades.

```bash
python -m unittest discover -s tests -q
```

These are software tests, not PLE scores or official container smoke tests. `TRACE_FINDINGS.json` records the old measurements and source hashes without reproducing task inputs.

## Reproduce the paired experiment

Use Python 3.12 with the kit dependencies installed. The existing official PLE kit, Docker, Harbor, dataset access, Ollama and the authenticated local model gate must work in the execution environment. No permission settings are changed by these scripts.

For the existing Mac setup, [run the prepared pilot](docs/RUN_NEXT.md) with `bash run_local_pilot.sh --start-services`. This explicit option starts missing Ollama and Caddy services for the pilot and stops only services it started. Use `--run` when both already work. The local kit has committed Docker compatibility changes; every new study records the upstream base and changed paths. Uncommitted tracked kit changes are rejected, and the kit must stay fixed between paired jobs.

The local authenticated gate listed both proposed models, `qwen3.5:4b` and `qwen3.5:9b`, during the first launch. The 4B model completed the container smoke and MCP checks; the 9B model has not yet run in this study. They are from the same family; this satisfies a two-model study only after both runs complete, and does not establish cross-family generalization.

The local gate is `http://localhost:8090/v1`. Its credential file must contain only `MODEL_API_KEY`, have mode 600, and remain outside the source and run directories. Existing paid-provider credentials and proxy settings are not inherited. Configure a sufficient model context before the study; the wrapper's conversation limit is 24,000 characters, not a claim about the server's context capacity.

Prepare the four paired configurations without inference:

```bash
python run_study.py --kit /path/to/ple-kit --work /path/to/new-pilot-plan
```

Run the same paired single-task pilot in an authorized environment:

```bash
python run_study.py --kit /path/to/ple-kit --work /path/to/new-pilot-run \
  --env-file /path/to/private/local.env --run
```

The source must be committed and clean. Each job receives a fresh repository. Both variants use identical prompts, budgets and models; only the handoff flag differs. The default is 40 calls, 240,000 accounted tokens, 4,096 output tokens per call, one repair and the existing 25-minute pilot watchdog. Those settings differ from the historical 20-call pilots, so compare the new paired runs with each other.

Before model inference, the runner locates Harbor through `HARBOR`, the command path, or the existing installation at `../bin/harbor` relative to the kit. It runs the kit's own version and dependency checks, preserves `HARBOR` for evaluation subprocesses and records the executable and version in the study manifest. The existing Harbor 0.20.0 installation passed this check after the initial path failure.

The runner then performs the official technical check, evaluation and artifact export. It records complete measured results immediately. The official no-usable-artifacts refusal remains a measured result with `artifact_export: refused`, and the paired study continues without committing those artifacts or claiming a postcheck pass. Accepted exports are committed and receive the full technical check. Unexpected command failures, missing technical stages, model mismatches, incomplete grading and changed dataset revisions still stop the study. Old results and existing directories are never overwritten.

A local-model check can pass its executed stages while reporting `unready: own-model`. That is recorded explicitly. It is not a sponsored-model connectivity pass or a claim that the candidate is submission-ready.

After inspecting the pilot, expand the same comparison:

```bash
python run_study.py --kit /path/to/ple-kit --work /path/to/new-full-run \
  --env-file /path/to/private/local.env --tasks all --run
```

That is **116 task runs**: 29 tasks × two models × two handoff settings. For repeated ablations or a budget curve, use fresh work directories with `--repeats 3` and `--calls 20`, `40`, or `80`. Repeats are independent runs, not controlled random seeds; `--trials 1` in the official runner controls concurrency.

The original stage-2 reference remains pinned until a candidate has real evidence. The competition permits changing the local model declaration to a sponsored model with disclosure. Do not edit artifact provenance or present the local judge as the official judge.

## Current blockers

The initial Harbor path problem was fixed, and the participant's Terminal then completed the first 4B engineering evaluation. It scored zero and produced no usable exported files. The runner raised on the artifact-export failure before recording the complete measurement in `study.json`, so that manifest still lists zero completed jobs; the saved `results.json` proves one measured failure. Three configurations remain unrun.

The entire `/tmp/axis-ple-current-20261130` directory is now absent, including the kit Python, Harbor and local gate configuration. The launch command therefore cannot start. Study accounting is now corrected and tested. Restore the runtime in a persistent location before another paired run. Docker and localhost access from this Work task remain restricted. The paired comparison, full 29-task comparison, repeated budget study and sponsored-model check remain incomplete.

The older `QUALIFICATION*`, `pilot-metadata.json` and budget-repair documents are historical records. They do not certify this candidate.

## Attribution

Apache-2.0; original copyright notices and `NOTICE` are retained. AXIS derives from Google's plan-verify example and official task bridge. No task solutions or grader logic are embedded in this runtime. The public submission template, PLE kit and competition rules remain authoritative.

Sources: [PLE competition](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview), [official kit](https://github.com/google-research/ple), [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling).
