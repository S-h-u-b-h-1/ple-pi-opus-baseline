# Produce the missing evaluation evidence

Current verdict: **not yet qualified or demonstrated competitive for the Top 100**. The saved Kaggle writeup is submitted; that does not establish technical qualification or a judged rank.

On 1 December 2026, this task again received a Docker socket permission denial and an Ollama localhost permission denial. Docker Desktop was subsequently started, and the participant's terminal confirmed Docker 29.10.1 with 11 CPUs. That terminal then stopped because Ollama was not running. The local kit Python and private gate credential file exist. No new model run was made.

From a Mac Terminal that already has access to those services, run:

```bash
bash run_local_pilot.sh --start-services
```

Run it from this repository, or use the script's full path. This starts Ollama and the existing Caddy gate only if their ports refuse connections, verifies authentication and both cached model IDs, then launches four paired single-task runs. Existing services are reused. Services started by this command stop when the pilot exits; logs stay in a separate private sibling directory. No service is restarted, no software is installed, and no permissions are changed. An access denial or unexpected listener stops the command. Keep the terminal open; builds and grading are additional to the 25-minute per-task harness limit.

Use `--run` instead if you have already started both services yourself. New Ollama instances use a 16,384-token context and one concurrent request. Existing instances retain their configuration. The Caddy gate retains its existing key and local port 8090; missing or incorrect credentials must be rejected before any evaluation starts.

The launcher defaults to the existing kit and credential paths under `/tmp/axis-ple-current-20261130/`. Override them with `PLE_KIT` and `PLE_LOCAL_ENV` if they move. Credentials stay outside the repository and are never printed. `--prepare` creates configuration snapshots without inference.

The current local kit includes committed Apple Silicon / Docker Compose compatibility changes. Study manifests now record its upstream base and changed paths, reject uncommitted tracked kit edits, and stop if the kit changes between paired jobs. These are local results, not organizer certification.

After the pilot, inspect actual native deliverables and grades. A zero score is a measured failure, not a readiness pass. Expand to the 29-task comparison only after fixing any pilot failures. Then run repeated ablations and budget comparisons, select the evidenced candidate, commit its artifacts, and complete the full check with the declared sponsored model.

The Top-100 decision remains the organizers' Stage-1 judgment. There is no observed rank, cutoff or certificate that this script can manufacture.
