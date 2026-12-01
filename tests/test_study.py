"""Experiment accounting tests; synthetic fixtures are never benchmark evidence."""
import json
from pathlib import Path
import tempfile
import subprocess
import unittest

from run_study import matrix, configuration, result_summary, kit_provenance


class StudyTests(unittest.TestCase):
    def test_paired_design_varies_only_the_handoff_flag(self):
        jobs = matrix(["qwen3.5:4b", "qwen3.5:9b"], 40, 3)
        self.assertEqual(len(jobs), 12)
        self.assertEqual(len({j["id"] for j in jobs}), 12)
        for before, after in zip(jobs[::2], jobs[1::2]):
            self.assertEqual(configuration(before).replace("h0", "h1").replace('EVIDENCE_HANDOFF: "0"', 'EVIDENCE_HANDOFF: "1"'),
                             configuration(after))

    def test_rejects_unsupported_models_and_invalid_budgets(self):
        for models, calls, repeats in [(["paid-model"],40,1),(["qwen3.5:4b"]*2,40,1),
                                       (["qwen3.5:4b"],0,1),(["qwen3.5:4b"],40,0)]:
            with self.assertRaises(ValueError):
                matrix(models, calls, repeats)

    def summary(self, tasks, complete=True):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "results.json"
            p.write_text(json.dumps({"tasks": tasks, "complete": complete}))
            return result_summary(p, ["a", "b"])

    def test_missing_grade_is_not_counted_as_zero_or_full_evaluation(self):
        result = self.summary([{"id":"a","measured":True,"reward":0.5},
                               {"id":"b","measured":False,"reward":None}], False)
        self.assertEqual(result["measured_mean"], 0.5)
        self.assertIsNone(result["full_task_mean"])
        self.assertEqual(result["unmeasured_tasks"], ["b"])

    def test_observed_zero_counts_and_boolean_reward_does_not(self):
        result = self.summary([{"id":"a","measured":True,"reward":0},
                               {"id":"b","measured":True,"reward":1}])
        self.assertEqual(result["full_task_mean"], 0.5)
        result = self.summary([{"id":"a","measured":True,"reward":False},
                               {"id":"b","measured":True,"reward":1}])
        self.assertIsNone(result["full_task_mean"])

    def test_different_or_duplicate_task_coverage_is_rejected(self):
        for ids in [("a","a"),("a","c")]:
            with self.assertRaises(RuntimeError):
                self.summary([{"id":i,"measured":True,"reward":0} for i in ids])


class KitProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        (self.repo / "runner.py").write_text("original\n")
        self.git("add", "runner.py")
        self.git("commit", "-qm", "Upstream snapshot")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=self.repo, text=True).strip()

    def test_records_committed_compatibility_changes_against_upstream(self):
        upstream = self.git("rev-parse", "HEAD")
        (self.repo / "runner.py").write_text("compatibility change\n")
        self.git("commit", "-qam", "Local adaptation")
        result = kit_provenance(self.repo)
        self.assertEqual(result["upstream_commit"], upstream)
        self.assertNotEqual(result["commit"], upstream)
        self.assertEqual(result["changed_paths"], ["runner.py"])

    def test_rejects_uncommitted_tracked_runner_edits(self):
        (self.repo / "runner.py").write_text("unrecorded change\n")
        with self.assertRaisesRegex(RuntimeError, "tracked kit changes"):
            kit_provenance(self.repo)

    def test_runtime_cache_does_not_make_tracked_source_dirty(self):
        (self.repo / ".cache").mkdir()
        (self.repo / ".cache" / "download").write_text("cache\n")
        self.assertEqual(kit_provenance(self.repo)["changed_paths"], [])

