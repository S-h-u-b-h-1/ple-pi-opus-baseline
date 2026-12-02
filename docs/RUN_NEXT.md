# Produce the missing evaluation evidence

Current verdict: **not yet qualified or demonstrated competitive for the Top 100**. The saved Kaggle writeup is submitted; that does not establish technical qualification or a judged rank.

## Update — 2 December 2026

The command below is currently blocked: `/tmp/axis-ple-current-20261130` no longer exists. This removes the kit, its Python environment, Harbor and the private local gate setup. Running the same command again will stop at the missing kit Python.

The last working launch, `paired-pilot-20261201-222525-39109`, did complete one measured engineering evaluation. Its 4B handoff-disabled configuration scored **0.000 in 664 seconds**. The 1,098-byte starter IFC remained unchanged; the grader reported `file:no_buildings`. Export had no usable task files, so the runner exited before appending the measurement to the study manifest or starting the other three configurations. See [the progress record](PROGRESS_2026-12-02.md) and its hashed evidence.

The immediate work is to restore the runtime outside temporary storage, preserve complete zero-score measurements separately from artifact acceptance, and finish the paired comparison. The generation failure must be addressed before extending to all 29 tasks. Do not treat the incomplete comparison as evidence that handoff helped or failed.

## Earlier launch instructions

On 1 December 2026, the participant's Terminal successfully started the local services and ran the first configuration, `qwen3.5-4b-h0-c40-r1`. All seven required technical stages passed: schema, files, build, model, listen, smoke and MCP. The check reported `unready: own-model`, with the expected missing-artifacts warning before evaluation. Evaluation then stopped because Harbor was absent from the subprocess path. No engineering task ran and no new score exists.

The existing Harbor 0.20.0 installation was found at `/tmp/axis-ple-current-20261130/bin/harbor`. Its official dependency check passes, including the kit agent and websockets imports. The runner now discovers this installation, retains the `HARBOR` override and checks dependencies before any model inference. The failed study remains preserved under `paired-pilot-20261201-214422-33371`; the next launch uses a fresh directory.

From a Mac Terminal that already has access to those services, run:

```bash
bash run_local_pilot.sh --start-services
```

Run it from this repository, or use the script's full path. This starts Ollama and the existing Caddy gate only if their ports refuse connections, verifies authentication and both cached model IDs, then launches four paired single-task runs. Existing services are reused. Services started by this command stop when the pilot exits; logs stay in a separate private sibling directory. No service is restarted, no software is installed, and no permissions are changed. An access denial or unexpected listener stops the command. Keep the terminal open; builds and grading are additional to the 25-minute per-task harness limit.

Use `--run` instead if you have already started both services yourself. New Ollama instances use a 16,384-token context and one concurrent request. Existing instances retain their configuration. The Caddy gate retains its existing key and local port 8090; missing or incorrect credentials must be rejected before any evaluation starts.

The launcher defaults to the existing kit and credential paths under `/tmp/axis-ple-current-20261130/`. Override them with `PLE_KIT` and `PLE_LOCAL_ENV` if they move. Set `HARBOR` only if its executable moves outside the command path and the kit's sibling `bin` directory. Credentials stay outside the repository and are never printed. `--prepare` creates configuration snapshots without inference.

Once the missing runtime is restored, a launch should print `Harbor 0.20.0 dependency check passed` before `Starting qwen3.5-4b-h0-c40-r1`. The current Work task still lacks Docker and localhost access, so the evaluation must run from the participant's Terminal.

The current local kit includes committed Apple Silicon / Docker Compose compatibility changes. Study manifests now record its upstream base and changed paths, reject uncommitted tracked kit edits, and stop if the kit changes between paired jobs. These are local results, not organizer certification.

After the pilot, inspect actual native deliverables and grades. A zero score is a measured failure, not a readiness pass. Expand to the 29-task comparison only after fixing any pilot failures. Then run repeated ablations and budget comparisons, select the evidenced candidate, commit its artifacts, and complete the full check with the declared sponsored model.

The Top-100 decision remains the organizers' Stage-1 judgment. There is no observed rank, cutoff or certificate that this script can manufacture.
