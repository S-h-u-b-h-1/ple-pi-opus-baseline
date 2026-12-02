#!/usr/bin/env python3
"""Paired local-model study using the official runner; no inference unless --run."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess

SOURCE = Path(__file__).resolve().parent
MODELS = ("qwen3.5:4b", "qwen3.5:9b")
ENDPOINT = "http://localhost:8090/v1"
REQUIRED_STAGES = {"submission.yaml", "files", "build", "model", "listen", "smoke", "mcp"}


def matrix(models, calls, repeats):
    if not models or any(m not in MODELS for m in models) or len(set(models)) != len(models):
        raise ValueError("Select distinct installed study models")
    if calls not in (20, 40, 80) or not 1 <= repeats <= 3:
        raise ValueError("Use 20, 40 or 80 calls and 1–3 independent repeats")
    return [{"id": f"{m.replace(':', '-')}-h{h}-c{calls}-r{r}",
             "model": m, "handoff": h, "calls": calls, "repeat": r}
            for r in range(1, repeats + 1) for m in models for h in (0, 1)]


def local_environment():
    keys = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL",
            "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_HOME", "HF_TOKEN_PATH",
            "XDG_CACHE_HOME", "SSL_CERT_FILE", "SSL_CERT_DIR", "UV_CACHE_DIR", "HARBOR")
    return {k: os.environ[k] for k in keys if k in os.environ}


def command(args, cwd, *, log=None, check=True):
    if log is None:
        return subprocess.check_output(args, cwd=cwd, env=local_environment(), text=True).strip()
    with log.open("x") as stream:
        result = subprocess.run(args, cwd=cwd, env=local_environment(), stdout=stream,
                                stderr=subprocess.STDOUT, check=False)
    if check and result.returncode:
        raise RuntimeError(f"Official command failed ({result.returncode}); inspect {log.name}")
    return result.returncode


def check_evaluator(kit):
    """Reuse the existing evaluator and validate it before model inference."""
    selected = os.environ.get("HARBOR") or shutil.which("harbor")
    if not selected:
        selected = str(kit.parent / "bin" / "harbor")
    executable = shutil.which(selected)
    if not executable:
        raise RuntimeError("Harbor is unavailable; set HARBOR to the existing executable")
    os.environ["HARBOR"] = executable
    probe = (
        "import sys\nfrom eval.run import check_harbor, harbor_python, HARBOR_VERSION\n"
        "if harbor_python(sys.argv[1]) is None:\n"
        "    sys.exit('Cannot verify Harbor interpreter')\n"
        "check_harbor(sys.argv[1])\nprint(HARBOR_VERSION)"
    )
    version = command([str(kit / ".venv/bin/python"), "-c", probe, executable], kit)
    return {"executable": executable, "version": version}


def kit_provenance(kit):
    if command(["git", "status", "--porcelain", "--untracked-files=no"], kit):
        raise RuntimeError("Commit or resolve tracked kit changes before running a study")
    upstream = command(["git", "merge-base", "HEAD", "origin/main"], kit)
    return {"commit": command(["git", "rev-parse", "HEAD"], kit),
            "upstream_commit": upstream,
            "changed_paths": command(["git", "diff", "--name-only", upstream, "HEAD"], kit).splitlines()}


def check_report(path):
    data = json.loads(path.read_text())
    passed = {s["name"] for s in data.get("stages", []) if s["status"] == "pass"}
    if not REQUIRED_STAGES <= passed or any(s["status"] == "fail" for s in data.get("stages", [])):
        raise RuntimeError("Required official technical stages did not all pass")
    return {"ready": data.get("ready", False), "unready": data.get("unready"),
            "stages": data["stages"]}


def result_summary(path, expected_tasks):
    data = json.loads(path.read_text())
    tasks = data.get("tasks", [])
    ids = [t.get("id") for t in tasks]
    if len(ids) != len(set(ids)) or set(ids) != set(expected_tasks):
        raise RuntimeError("Official task coverage differs from the requested study")
    measured = [t for t in tasks if t.get("measured") and isinstance(t.get("reward"), (int, float))
                and not isinstance(t.get("reward"), bool) and 0 <= t["reward"] <= 1]
    return {"complete": data.get("complete") is True, "model": data.get("model"),
            "tasks_revision": data.get("tasks_revision"), "task_count": len(tasks),
            "measured_count": len(measured),
            "measured_mean": sum(t["reward"] for t in measured) / len(measured) if measured else None,
            "full_task_mean": sum(t["reward"] for t in measured) / len(tasks)
                if tasks and len(measured) == len(tasks) and data.get("complete") is True else None,
            "unmeasured_tasks": [t["id"] for t in tasks if t not in measured],
            "results_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def record_evaluation(manifest, manifest_path, job, output, returncode, log):
    """Preserve a measured result even when the runner refuses its artifacts."""
    summary = result_summary(output / "results.json", manifest["tasks"])
    if summary["model"] != "openai-compatible/" + job["model"]:
        raise RuntimeError("Result model does not match the requested model")
    if not summary["complete"] or summary["measured_count"] != len(manifest["tasks"]):
        raise RuntimeError("Evaluation is incomplete; preserve it and resolve the missing grades")
    if manifest["results"] and summary["tasks_revision"] != manifest["results"][0]["tasks_revision"]:
        raise RuntimeError("Dataset changed between jobs; do not compare these runs")
    # This is the official runner's observed export-refusal exit, not a generic
    # permission to ignore process errors. Keep an unexpected exit fatal.
    lines = log.read_text().strip().splitlines()
    refused = (returncode == 1 and any(line.lstrip().startswith("REFUSED  ") for line in lines)
               and bool(lines) and lines[-1] ==
               "not ready to commit: the server would refuse these artifacts (the REFUSED lines above); fix what they say, run the dev set again, and commit then")
    summary.update(id=job["id"], evaluation_exit_code=returncode,
                   artifact_export="refused" if refused else "pending_check" if returncode == 0 else "runner_failed")
    manifest["results"].append(summary)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    if returncode and not refused:
        raise RuntimeError(f"Evaluation was measured but the runner failed ({returncode}); inspect {log.name}")
    return summary


def configuration(job):
    return f'''name: axis-study-h{job["handoff"]}
model_api: openai-compatible/{job["model"]}
model_base_url: https://llm.example.org/v1
install: >-
  uv venv --python 3.12 /opt/harness/venv
  && uv pip install --python /opt/harness/venv/bin/python -r {{src}}/requirements.txt
serve: /opt/harness/venv/bin/python {{src}}/pilot_serve.py
env:
  MAX_MODEL_CALLS: "{job["calls"]}"
  MAX_TOTAL_TOKENS: "{job["calls"] * 6000}"
  MAX_OUTPUT_TOKENS: "4096"
  MAX_REPAIR_ROUNDS: "1"
  EVIDENCE_HANDOFF: "{job["handoff"]}"
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True, help="New study directory outside the source repo")
    ap.add_argument("--env-file", type=Path, help="Existing private local gate credential, outside entries")
    ap.add_argument("--models", nargs="+", choices=MODELS, default=list(MODELS))
    ap.add_argument("--calls", type=int, default=40)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--tasks", default="data-center-site-model", help="Comma-separated IDs, or all for 29 tasks")
    ap.add_argument("--run", action="store_true", help="Run official checks and evaluations after preparing")
    args = ap.parse_args()
    kit, work = args.kit.resolve(), args.work.resolve()
    if work.exists() or work == SOURCE or SOURCE in work.parents:
        ap.error("--work must be a new directory outside the source repository")
    if not (kit / "eval/run.py").is_file():
        ap.error("--kit must be the full official PLE checkout")
    if command(["git", "status", "--porcelain"], SOURCE):
        ap.error("Commit the candidate source before preparing a reproducible study")
    provenance = kit_provenance(kit)
    jobs = matrix(args.models, args.calls, args.repeats)
    env_file = args.env_file.resolve() if args.env_file else None
    evaluator = None
    if args.run:
        if not env_file or not env_file.is_file() or stat.S_IMODE(env_file.stat().st_mode) & 0o077:
            ap.error("--run needs a private existing --env-file (mode 600)")
        lines = env_file.read_text().strip().splitlines()
        if len(lines) != 1 or not lines[0].startswith("MODEL_API_KEY=") or len(lines[0].split("=", 1)[1]) < 16:
            ap.error("The local credential file must contain only MODEL_API_KEY")
        if env_file == SOURCE or SOURCE in env_file.parents or work in env_file.parents:
            ap.error("Keep credentials outside source and study directories")
        evaluator = check_evaluator(kit)
        print(f"Harbor {evaluator['version']} dependency check passed: {evaluator['executable']}", flush=True)
    work.mkdir(parents=True)
    task_ids = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if args.tasks == "all":
        # Read only the public task index, never evaluator implementations.
        import yaml
        index = yaml.safe_load((kit / "eval/dev_set.yaml").read_text())
        task_ids = [task["id"] for task in index["tasks"]]
        if not isinstance(task_ids, list) or len(task_ids) != 29 or not all(isinstance(t, str) for t in task_ids):
            raise RuntimeError("Review the changed official dev-set index before a full run")
    if not task_ids or len(set(task_ids)) != len(task_ids):
        raise ValueError("Task selection must be nonempty and unique")
    manifest = {"source_commit": command(["git", "rev-parse", "HEAD"], SOURCE),
                "kit_commit": provenance["commit"], "kit_provenance": provenance,
                "evaluator": evaluator,
                "tasks": task_ids, "jobs": jobs, "run_requested": args.run,
                "judge": "local runner default; verify actual judge metadata in each result",
                "task_runs": len(jobs) * len(task_ids), "results": []}
    manifest_path = work / "study.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    tracked = command(["git", "ls-files"], SOURCE).splitlines()
    for job in jobs:
        folder = work / job["id"]
        entry = folder / "entry"
        entry.mkdir(parents=True)
        for name in tracked:
            source = SOURCE / name
            if source.is_symlink() or name.startswith("artifacts/"):
                raise RuntimeError("Study source must contain code, not symlinks or evaluation outputs")
            target = entry / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (entry / "submission.yaml").write_text(configuration(job))
        command(["git", "init", "-q"], entry)
        command(["git", "add", "--all"], entry)
        command(["git", "commit", "-qm", "Freeze local paired study configuration"], entry)
        job["entry_commit"] = command(["git", "rev-parse", "HEAD"], entry)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        if not args.run:
            continue
        if kit_provenance(kit) != provenance:
            raise RuntimeError("Kit changed after study preparation; preserve the study and investigate")
        print(f"Starting {job['id']}; logs: {folder}", flush=True)
        base = ["uv", "run", "--no-sync", "python"]
        common = ["--env-file", str(env_file), "--model-base-url", ENDPOINT]
        check_dir = folder / "check-before"
        command(base + ["-m", "kit", "check", str(entry), "--work", str(check_dir)] + common,
                kit, log=folder / "check-before.log")
        check_report(check_dir / "check.json")
        output = folder / "evaluation"
        evaluation_log = folder / "evaluation.log"
        returncode = command(base + ["eval/run.py", str(entry), "--tasks", ",".join(task_ids),
                        "--trials", "1", "--attempts", "3", "--out", str(output)] + common,
                kit, log=evaluation_log, check=False)
        summary = record_evaluation(manifest, manifest_path, job, output, returncode, evaluation_log)
        if summary["artifact_export"] == "refused":
            print(f"Measured {job['id']}: {summary['full_task_mean']:.3f}; artifacts refused. Continuing the study.", flush=True)
            continue
        command(["git", "add", "--", "artifacts"], entry)
        command(["git", "commit", "-qm", "Record official local evaluation artifacts"], entry)
        check_dir = folder / "check-after"
        command(base + ["-m", "kit", "check", str(entry), "--work", str(check_dir)] + common,
                kit, log=folder / "check-after.log")
        summary["technical_check"] = check_report(check_dir / "check.json")
        summary["artifact_commit"] = command(["git", "rev-parse", "HEAD"], entry)
        summary["artifact_export"] = "validated"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"study": str(manifest_path), "prepared_jobs": len(jobs),
                      "completed_jobs": len(manifest["results"]),
                      "validated_artifact_jobs": sum(r.get("artifact_export") == "validated" for r in manifest["results"]),
                      "task_runs": manifest["task_runs"]}))


if __name__ == "__main__":
    main()
