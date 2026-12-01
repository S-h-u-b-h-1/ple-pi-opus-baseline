# Produce the missing evaluation evidence

Current verdict: **not yet qualified or demonstrated competitive for the Top 100**. The saved Kaggle writeup is submitted; that does not establish technical qualification or a judged rank.

On 1 December 2026, this task again received a Docker socket permission denial and an Ollama localhost permission denial. The local kit Python and private gate credential file exist. No new model run was made.

From a Mac Terminal that already has access to those services, run:

```bash
bash run_local_pilot.sh --run
```

Run it from this repository, or use the script's full path. This launches four paired single-task runs: two cached Qwen models, each with and without the handoff. It uses the existing authenticated local gate and stops if a prerequisite or official technical stage fails. It does not start services or change permissions. It preserves results in a fresh sibling directory and prints that path. Keep the terminal open; builds and grading are additional to the 25-minute per-task harness limit.

The launcher defaults to the existing kit and credential paths under `/tmp/axis-ple-current-20261130/`. Override them with `PLE_KIT` and `PLE_LOCAL_ENV` if they move. Credentials stay outside the repository and are never printed. `--prepare` creates configuration snapshots without inference.

The current local kit includes committed Apple Silicon / Docker Compose compatibility changes. Study manifests now record its upstream base and changed paths, reject uncommitted tracked kit edits, and stop if the kit changes between paired jobs. These are local results, not organizer certification.

After the pilot, inspect actual native deliverables and grades. A zero score is a measured failure, not a readiness pass. Expand to the 29-task comparison only after fixing any pilot failures. Then run repeated ablations and budget comparisons, select the evidenced candidate, commit its artifacts, and complete the full check with the declared sponsored model.

The Top-100 decision remains the organizers' Stage-1 judgment. There is no observed rank, cutoff or certificate that this script can manufacture.
