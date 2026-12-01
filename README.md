# AXIS: planner-to-worker evidence handoff

An experimental branch for Shubhaang Kataruka's PLE entry. **This branch is not the submitted harness.** The Kaggle entry still points to the unchanged organizer Pi/Opus reference at `21bd64d0c3a8682c401755782d7f326dd1f31b17`.

The candidate is based on the measured AXIS pilot source `d03f7d3b9622c335b3126ab5097cdfd70fb3b9ba`. The first paired configuration passed all seven required technical stages on 1 December 2026, but stopped before its engineering task because Harbor was absent from the execution path. No new engineering score exists. Software validation: **120 passed, 2 skipped** out of 122 tests. The skips require localhost socket access.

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

The runner then performs the official technical check, evaluation and artifact export, commits the generated artifacts, and repeats the full technical check. It stops on a failed command, missing technical stage, model mismatch, incomplete grading or changed dataset revision. Old results and existing directories are never overwritten.

A local-model check can pass its executed stages while reporting `unready: own-model`. That is recorded explicitly. It is not a sponsored-model connectivity pass or a claim that the candidate is submission-ready.

After inspecting the pilot, expand the same comparison:

```bash
python run_study.py --kit /path/to/ple-kit --work /path/to/new-full-run \
  --env-file /path/to/private/local.env --tasks all --run
```

That is **116 task runs**: 29 tasks × two models × two handoff settings. For repeated ablations or a budget curve, use fresh work directories with `--repeats 3` and `--calls 20`, `40`, or `80`. Repeats are independent runs, not controlled random seeds; `--trials 1` in the official runner controls concurrency.

The original stage-2 reference remains pinned until a candidate has real evidence. The competition permits changing the local model declaration to a sponsored model with disclosure. Do not edit artifact provenance or present the local judge as the official judge.

## Current blockers

This Work task cannot connect to local Docker or Ollama because access is denied. The participant's Terminal can: its first 4B configuration passed schema, files, build, model, listen, smoke and MCP stages. The check reported `unready: own-model` and an expected missing-artifacts warning. Evaluation then stopped before running a task because Harbor was not on the inherited path. That launcher issue is fixed and its dependency probe passes; a new Terminal run is still required. The paired task results, full 29-task comparison, repeated budget study and sponsored-model check remain incomplete.

The older `QUALIFICATION*`, `pilot-metadata.json` and budget-repair documents are historical records. They do not certify this candidate.

## Attribution

Apache-2.0; original copyright notices and `NOTICE` are retained. AXIS derives from Google's plan-verify example and official task bridge. No task solutions or grader logic are embedded in this runtime. The public submission template, PLE kit and competition rules remain authoritative.

Sources: [PLE competition](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview), [official kit](https://github.com/google-research/ple), [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling).
