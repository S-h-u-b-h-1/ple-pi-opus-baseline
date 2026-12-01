# Qualification checkpoint — 30 November 2026

**Decision: HOLD. This is not a completed competition submission.**

The later [request-budget repair](REQUEST_BUDGET_FIX_2026-11-30.md) was merged onto
the recovered checkpoint without removing any earlier fixes or pilot setup.
Its current cloud-runner result is **84 passed, 0 failed, 0 skipped**, including
the two existing localhost WebSocket tests with the official protocol validator.
The table and recovery narrative below preserve the earlier Mac-runner result.
Neither run is a real engineering-task evaluation; coverage remains 0/29.

| Check | Observed result |
| --- | --- |
| Synthetic test suite | 79 passed, 0 failed; 2 real-loopback checks skipped |
| Harness/ledger/budget tests | 26 passed |
| Model transport tests | 19 passed with in-memory HTTP provider |
| Protocol tests | 16 passed with in-memory WebSocket frames |
| Real WebSocket loopback smoke | 2 skipped: localhost socket binding raised `PermissionError`; 0 transport checks passed |
| Engineering tool/validator tests | 17 passed using synthetic files and MCP replies |
| Integrated harness + transport + file tools | 1 passed, synthetic JSON deliverable |
| Python syntax | All 12 Python sources parsed under Python 3.12.16 |
| Official `kit validate` | Passed: axis-ple / google-cloud/claude-opus-5-5 |
| Official `kit check` | Not rerun; prior result not ready because MODEL_PROXY_URL / MODEL_PROXY_KEY were not configured |
| Official `kit artifacts` | Refused: artifacts directory absent; 0/29 usable, 29 missing |
| Docker build / live official smoke | Not run; local daemon socket access denied by execution environment |
| Real development task runs | 0/29 |
| Live model evaluation calls | 0 |
| Cross-model comparison / ablations | Not run |
| Kaggle writeup | Not created or submitted |
| GitHub publication | Not performed |

The suite used Python 3.12.16 and existing cached httpx 0.28.1, websockets 17.4 and
PyYAML 6.0.3. Artifact-check child processes also used Python 3.12.16. The normal
installation command is documented in README. No package installation or Docker
container build was validated in this environment. Machine-readable results are
in `qualification-2026-11-30.json`.

## Evidenced recovery repair

The recovered source checkpoint was `f9722ee3c0ed2c1fcd76597befa0fd4e59f553d9`.
Malformed model replies consisting of a bare Markdown fence, or a fenced label
with no newline, raised an uncaught `IndexError` in `json_object`. A malformed
planner response consequently ended the task before the worker could deliver;
a malformed review bypassed the normal unknown-review and bounded-repair path.

The parser now rejects that missing body with `ValueError`, which the existing
ledger and review parsers handle. Three regression tests failed before this
two-line runtime repair and pass afterward. They cover invalid and valid fences,
continued worker delivery after a malformed plan, and bounded repair after a
malformed review. This is software recovery evidence, not an engineering score.

The bridge was compared with the recovered official kit; its differences remain
metadata-only diagnostic redaction. New bounded loopback tests cover an actual
handshake, file/exec/usage exchanges, cancellation and exactly one terminal frame.
They could not run because this environment denies socket binding. They are not
substitutes for the official Docker smoke, and their skips are not passes.

Official kit source examined and used:
`google-research/ple@5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`.
The upstream code and reference sample are attributed under Apache-2.0.

## Blocking prerequisites

1. Dataset access was granted in the signed-in Hugging Face browser on 30 November.
   The observed revision is `9ca4de831267dd81750f958c6c6c58df6407104b`.
   This source-qualification run did not download or execute any development task.
2. A working local model endpoint still needs qualification. The current Kaggle
   overview permits local or personal-API models for artifact generation, followed
   by switching the final declaration to a sponsored model. Disclose the actual
   development model and judge; a free local model is an available route if the
   runner supports it. No paid model or remote model call was made for these checks.
3. The current execution environment cannot access the Docker daemon socket.
   A permitted Docker-capable runner is needed for official build and evaluation.
4. Only 26 GiB was available locally when inspected. Full benchmark worlds are
   large; use a runner with enough disk/RAM or verify one-task pilot requirements
   before downloading all images. No files were deleted to free space.

Kaggle overview and rules were inspected while signed in as Shubhaang Kataruka.
Rules had already been accepted. The page explicitly reported no writeup yet.
Final deadline: **6 January 2027 at 05:29 IST**.

## What remains before submission

Obtain access, run the official build/smoke and pilot, repair actual task failures,
run measured comparisons on 29 tasks with at least two models, generate genuine
artifacts, complete the writeup and evidence figures, and submit the final source
commit and Kaggle writeup. The source-only checkpoint must not be presented as a
qualified entry or as evidence of engineering task accuracy.
