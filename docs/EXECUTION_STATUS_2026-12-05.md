# AXIS execution and infrastructure status — 5 December 2026

This note supplements `INFRA_IFC_2026-12-05.md` and `RECOVERY_2026-12-05.md` without changing their historical measurements.

## Competition-rule discrepancy

The authenticated Kaggle overview explicitly allows a locally hosted open-weight model to generate Stage 1 development artifacts before changing `model_api` to a listed sponsored model. The official repository's `docs/rules.md` instead requires committed `artifacts/` to come from the same submitted harness **running its declared model**, forbidding another model. The pinned organizer discussion's November 20 reply supports the stricter interpretation for final artifact generation; another organizer reply permits local models in development but is ambiguous about submitted artifacts. The later discrepancy threads contain no definitive organizer answer at this checkpoint. The kit warns when the harness digest differs from the artifact manifest; that warning does not settle rule eligibility. The unsent, concise inquiry is in `ORGANIZER_INQUIRY_2026-12-05.md`. Until clarification, do not submit local-model exports as if they came from the declared sponsored model.

The kit's `docs/models.md` and schema list `google-cloud/claude-opus-5-5`; the competition website's shorter list also includes Opus 5.5. The Kaggle Stage 2 description offers sponsored inference for final re-runs, but the pinned organizer reply says no free participant development credits were available. The documented local Vertex gateway bills the participant's Google Cloud project. No authorized, zero-cost sponsored local gateway was found or launched.

## Environment inspected

- Docker Desktop **Engine running** on the Mac; the selected context is `desktop-linux`. Cached images include `plebench-serve`, `plebench-verifier-pref` and a `harbor-prebuilt` image. The host workspace's `docker info` cannot open `~/.docker/run/docker.sock`: permission denied. The engine being on does not grant this restricted shell Docker API access. No socket permissions were changed and the UI was used only for inspection.
- Docker Desktop shows 11 CPUs, **7.57 GiB configured memory** and 62–63 cached images. The kit's largest task recommends roughly **16.25 GiB** of Docker memory. The host volume had approximately **14 GiB free** at the latest inspection. No large rebuild, full dataset fetch or 29-task run was started.
- Harbor 0.20.0 executable with WebSocket support remains unavailable in the inspected authorized tool paths. The `harbor-prebuilt` cache proves an image exists; it does not prove the correct CLI version, permissions or usability.
- Official kit at `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`, 100 source blobs verified in the prior checkpoint. Its 29-task manifest requests Hugging Face revision `b3857a3fea39a695e18f845d4a88f29442e96e75`. The only saved task files are older revision `9ca4de831267dd81750f958c6c6c58df6407104b`; the current dataset is **not** downloaded.
- A native macOS IfcOpenShell module was not found. An x86_64 Linux wheel appears in older task caches but cannot validate the candidate on this ARM64 host. No native IFC schema or tessellation result is claimed.

## Execution mechanism and independent smoke

The worker's `run_script` protocol tool executes a newly written `.py` or `.sh` file in the task container via `Session.exec`, checks the process exit code, checks all declared expected output files with a separate container-side format and SHA-256 inspector, and requires each output to differ from its pre-execution digest. It reports per-file changes and errors, leaving any valid partial outputs in place for a targeted repair. The worker instruction explicitly requires this tool after generating a computational script. The existing guard also detects missing and unchanged outputs at work and review checkpoints. These gates check execution and basic file integrity, not engineering feasibility.

`tests/test_execution_protocol.py` exercises the actual `taskbridge._session` JSON request/response path against an in-memory synthetic evaluator and the official protocol request validators. It runs a synthetic generator over an existing JSON starter, verifies a changed serialized output and zero exit status, then runs a failing generator, verifies its nonzero exit status and retains its first valid output while its second expected output remains missing. **One protocol smoke passed.** It uses no real task, Docker, model, network socket or judge, so it yields no official score.

## Actual benchmark state and next gate

AXIS historical pilot: **0.000 on one of 29 public tasks**, with unchanged 1,098-byte IFC and `EXTRACTION_FAILED` / `file:no_buildings`. The new candidate has **zero newly evaluated public tasks**, no official artifact folders, no score change and no established hard-gate pass rate. The separate Pi/Opus reference's 28 usable artifact folders are not AXIS results. Existing Kaggle submission unchanged; additional expenditure $0.

To make an eligible zero-cost AXIS evaluation possible, obtain (1) Docker API execution in an explicitly authorized Mac shell with enough free disk and configured memory; (2) the correct Harbor 0.20.0 CLI with WebSockets and current dataset revision; and (3) an organizer-confirmed permitted local-model export route or a sponsored free development endpoint. Once those gates exist, run the official `kit check --cancel-test`, then `eval/run.py ../ple-axis --tasks data-center-site-model`, validate the IFC using a native parser and the actual evaluator, export with the kit and only then consider more tasks. Do not run the full dev set before the one-task path works.
