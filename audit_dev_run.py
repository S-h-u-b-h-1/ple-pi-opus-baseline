# Copyright 2026 Shubhaang Kataruka
# SPDX-License-Identifier: Apache-2.0
"""Read-only audit of a PLE dev-set result and the kit-generated artifacts."""
import argparse
import json
from pathlib import Path
import re


def expected_tasks(dev_set):
    tasks = {}
    current = None
    for line in Path(dev_set).read_text().splitlines():
        match = re.match(r"^- id: ([a-z0-9-]+)$", line)
        if match:
            current = match.group(1)
            tasks[current] = []
        elif current and line.startswith("  deliverables: ["):
            tasks[current] = re.findall(r"/(?:app|filesystem)/[^,\] ]+/?", line)
    if len(tasks) != 29:
        raise ValueError(f"expected 29 public tasks; found {len(tasks)}")
    return tasks


def task_artifacts(directory, task_id, deliverables):
    root = Path(directory) / task_id / "files"
    files = [p for p in root.rglob("*") if p.is_file() and not p.is_symlink()] if root.is_dir() else []
    relative = {p.relative_to(root).as_posix(): p for p in files}
    expected = [path.lstrip("/") for path in deliverables]
    matched = [name for name in relative if any(name.startswith(target) if target.endswith("/")
                                              else name == target for target in expected)]
    return {"files": len(files), "nonempty_files": sum(p.stat().st_size > 0 for p in files),
            "bytes": sum(p.stat().st_size for p in files),
            "expected_path_present": bool(matched), "matched_paths": matched[:20]}


def grade_details(result_dir, trial):
    if not isinstance(trial, str):
        return {}
    root = Path(result_dir).resolve()
    candidate = (root / trial / "verifier" / "metrics.json").resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return {}
    metrics = json.loads(candidate.read_text())
    errors = metrics.get("gate_errors")
    valid = metrics.get("valid")
    return {"hard_gate_pass": bool(valid) and not errors if errors is not None and valid is not None else None,
            "gate_errors": [str(e) for e in errors][:30] if isinstance(errors, list) else None,
            "verdict": metrics.get("verdict"),
            "rubric_items": metrics.get("rubric_items") if isinstance(metrics.get("rubric_items"), list) else None}


def audit(results_path, dev_set, artifact_dir):
    expected = expected_tasks(dev_set)
    results = json.loads(Path(results_path).read_text())
    revision_match = re.search(r"^tasks_revision: ([a-f0-9]+)$", Path(dev_set).read_text(), re.M)
    revision_match = bool(revision_match and results.get("tasks_revision") == revision_match.group(1))
    if not isinstance(results.get("tasks"), list):
        raise ValueError("results.json has no task list")
    measured = {row["id"]: row for row in results["tasks"] if row.get("measured") and row.get("id") in expected}
    rows = []
    for task_id, deliverables in expected.items():
        result = measured.get(task_id, {})
        tokens = result.get("tokens") or {}
        rows.append({"id": task_id, "measured": bool(result), "score": result.get("score") if result else None,
                     "seconds": result.get("seconds") if result else None,
                     "tokens": {key: tokens.get(key) for key in ("input", "cache", "output")} if result else None,
                     "artifacts": task_artifacts(artifact_dir, task_id, deliverables),
                     "grader": grade_details(Path(results_path).parent, result.get("trial")) if result else {}})
    return {"model": results.get("model"), "tasks_revision": results.get("tasks_revision"),
            "dev_set_revision_match": revision_match,
            "measured_tasks": len(measured), "expected_tasks": len(expected),
            "complete_dev_score": sum(row["score"] for row in rows) / 29 if revision_match and len(measured) == 29 and
                                  all(isinstance(row["score"], (int, float)) for row in rows) else None,
            "tasks_with_expected_artifact": sum(row["artifacts"]["expected_path_present"] for row in rows),
            "tasks": rows,
            "note": "File presence is not engineering correctness. Missing rubric details remain null."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="kit-generated results.json")
    parser.add_argument("--dev-set", type=Path, default=Path(__file__).parent / "docs/dev_set_snapshot.yaml")
    parser.add_argument("--artifacts", type=Path, help="kit-generated artifacts/; defaults beside results.json")
    parser.add_argument("--out", type=Path, help="JSON report destination; stdout when omitted")
    args = parser.parse_args()
    report = audit(args.results, args.dev_set, args.artifacts or args.results.parent / "artifacts")
    output = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
