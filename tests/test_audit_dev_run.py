"""Synthetic partial-run audit. It cannot establish a PLE score."""
import json
from pathlib import Path
import tempfile
import unittest

from audit_dev_run import audit


class AuditTests(unittest.TestCase):
    def test_partial_run_does_not_become_full_score(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "results.json").write_text(json.dumps({"model": "local-test", "tasks": [
                {"id": "data-center-site-model", "measured": True, "score": 0.0, "seconds": 7,
                 "tokens": {"input": 12, "output": 8}}]}))
            out = root / "artifacts/data-center-site-model/files/app/files/frontier__DCBim__p6_002/submission"
            out.mkdir(parents=True)
            (out / "model.ifc").write_text("native output")
            report = audit(root / "results.json", Path(__file__).resolve().parents[1] /
                           "docs/dev_set_snapshot.yaml", root / "artifacts")
            self.assertEqual(report["measured_tasks"], 1)
            self.assertFalse(report["dev_set_revision_match"])
            self.assertIsNone(report["complete_dev_score"])
            self.assertEqual(report["tasks_with_expected_artifact"], 1)
            self.assertEqual(len(report["tasks"]), 29)


if __name__ == "__main__":
    unittest.main()
