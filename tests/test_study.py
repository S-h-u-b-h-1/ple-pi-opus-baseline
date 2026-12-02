"""Experiment accounting tests; synthetic fixtures are never benchmark evidence."""
import json
import os
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

from run_study import matrix, configuration, result_summary, kit_provenance, local_environment, check_evaluator, record_evaluation


class EvaluatorSetupTests(unittest.TestCase):
    def test_preserves_evaluator_path_without_paid_credentials(self):
        with patch.dict(os.environ, {"PATH": "/usr/bin", "HARBOR": "/local/bin/harbor",
                                    "OPENAI_API_KEY": "fixture", "MODEL_PROXY_KEY": "fixture"}, clear=True):
            self.assertEqual(local_environment(), {"PATH": "/usr/bin", "HARBOR": "/local/bin/harbor"})

    def test_reuses_cached_evaluator_when_it_is_not_on_path(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"PATH": ""}, clear=True):
            root = Path(folder)
            harbor = root / "bin/harbor"
            harbor.parent.mkdir()
            harbor.write_text("#!/bin/sh\nexit 0\n")
            harbor.chmod(0o700)
            with patch("run_study.command", return_value="0.20.0") as probe:
                result = check_evaluator(root / "ple-kit")
            self.assertEqual(result, {"executable": str(harbor), "version": "0.20.0"})
            self.assertEqual(local_environment()["HARBOR"], str(harbor))
            self.assertEqual(probe.call_args.args[0][-1], str(harbor))
            self.assertIn("check_harbor(sys.argv[1])", probe.call_args.args[0][2])

    def test_invalid_explicit_evaluator_fails_before_probe(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, {"PATH": "", "HARBOR": str(Path(folder) / "missing")}, clear=True):
            with patch("run_study.command") as probe:
                with self.assertRaisesRegex(RuntimeError, "set HARBOR"):
                    check_evaluator(Path(folder) / "ple-kit")
            probe.assert_not_called()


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


class EvaluationRecordingTests(unittest.TestCase):
    REFUSAL = ("  REFUSED  no dev task in artifacts/ has usable artifacts (see each task's reasons)\n"
               "not ready to commit: the server would refuse these artifacts (the REFUSED lines above); fix what they say, run the dev set again, and commit then\n")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        self.path = self.output / "study.json"
        self.log = self.output / "evaluation.log"
        self.log.write_text(self.REFUSAL)
        self.manifest = {"tasks": ["a"], "results": []}
        self.job = {"id": "synthetic-h0", "model": "qwen3.5:4b"}
        self.data = {"model": "openai-compatible/qwen3.5:4b", "complete": True,
                     "tasks_revision": "synthetic-revision", "tasks": [{"id": "a", "measured": True, "reward": 0.0}]}

    def record(self, code=1):
        (self.output / "results.json").write_text(json.dumps(self.data))
        return record_evaluation(self.manifest, self.path, self.job, self.output, code, self.log)

    def test_export_refusal_preserves_zero_score_without_claiming_ready_artifacts(self):
        result = self.record()
        saved = json.loads(self.path.read_text())["results"]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["full_task_mean"], 0.0)
        self.assertEqual(result["artifact_export"], "refused")
        self.assertNotIn("technical_check", result)
        self.assertNotIn("artifact_commit", result)

    def test_success_preserves_measurement_before_postcheck(self):
        self.log.write_text("done\n")
        result = self.record(0)
        self.assertEqual(result["artifact_export"], "pending_check")
        self.assertEqual(len(json.loads(self.path.read_text())["results"]), 1)

    def test_other_failures_remain_fatal_even_when_measurement_exists(self):
        for code, log in [(2, self.REFUSAL), (1, "unexpected runner error\n"),
                          (1, self.REFUSAL + "later unrelated error\n")]:
            with self.subTest(code=code, log=log):
                self.manifest["results"] = []
                self.log.write_text(log)
                with self.assertRaisesRegex(RuntimeError, "runner failed"):
                    self.record(code)
                result = json.loads(self.path.read_text())["results"][0]
                self.assertEqual(result["artifact_export"], "runner_failed")
                self.assertEqual(result["full_task_mean"], 0.0)

    def test_incomplete_result_is_never_promoted_by_export_refusal(self):
        self.data["complete"] = False
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.record()
        self.assertEqual(self.manifest["results"], [])

    def test_wrong_model_is_rejected(self):
        self.data["model"] = "openai-compatible/qwen3.5:9b"
        with self.assertRaisesRegex(RuntimeError, "model does not match"):
            self.record()

    def test_dataset_change_is_rejected(self):
        self.manifest["results"] = [{"tasks_revision": "other-revision"}]
        with self.assertRaisesRegex(RuntimeError, "Dataset changed"):
            self.record()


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

