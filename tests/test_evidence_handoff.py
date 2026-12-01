"""Phase-handoff regressions; no model inference or benchmark scores."""
import json
from types import SimpleNamespace
import unittest

from harness import Config, Harness, parse_ledger
from test_harness import Client, Session, Router, PLAN, PASS, inspection, response


class EvidenceRouter(Router):
    async def execute(self, name, args, role):
        self.calls.append((name, args, role))
        return "source_measurement_N=713; source=measurements.csv row 2"


def read_source(path="/app/measurements.csv"):
    return response("", [{"id": "source", "type": "function", "function": {
        "name": "read_file", "arguments": json.dumps({"path": path})}}])


def configured(enabled=True):
    return SimpleNamespace(**{**vars(Config(max_calls=20, max_repairs=0)),
                              "evidence_handoff": enabled})


class EvidenceHandoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_observation_reaches_worker_even_with_invalid_ledger(self):
        for plan in (PLAN, "not a ledger"):
            client = Client([read_source(), plan, "Draft", inspection(), PASS])
            h = Harness(Session(), client, EvidenceRouter(), configured())
            await h.run()
            worker = next(r for r in client.requests if r[0]["content"].startswith("Complete the"))
            self.assertIn("source_measurement_N=713", worker[1]["content"])
            self.assertIn("/app/measurements.csv", worker[1]["content"])
            self.assertIn("earlier observations", worker[1]["content"])
            reviewer = next(r for r in client.requests if r[0]["content"].startswith("Independently"))
            self.assertNotIn("source_measurement_N=713", reviewer[1]["content"])

    async def test_disabled_ablation_preserves_original_worker_input(self):
        client = Client([read_source(), PLAN, "Draft", inspection(), PASS])
        h = Harness(Session(), client, EvidenceRouter(), configured(False))
        await h.run()
        worker = next(r for r in client.requests if r[0]["content"].startswith("Complete the"))
        expected = Session.instruction + "\n\nRequirement ledger:\n" + json.dumps(parse_ledger(PLAN).as_dict())
        self.assertEqual(worker[1]["content"], expected)

    async def test_output_snapshot_is_not_handed_off_as_source(self):
        client = Client([read_source("out.json"), PLAN, "Draft", inspection(), PASS])
        h = Harness(Session(), client, EvidenceRouter(), configured())
        await h.run()
        worker = next(r for r in client.requests if r[0]["content"].startswith("Complete the"))
        self.assertNotIn("source_measurement_N=713", worker[1]["content"])

    async def test_failed_reads_are_not_handed_off(self):
        class FailedRouter(EvidenceRouter):
            async def execute(self, name, args, role):
                return "error: source_measurement_N=713 could not be read"
        client = Client([read_source(), PLAN, "Draft", inspection(), PASS])
        h = Harness(Session(), client, FailedRouter(), configured())
        await h.run()
        worker = next(r for r in client.requests if r[0]["content"].startswith("Complete the"))
        self.assertNotIn("source_measurement_N=713", worker[1]["content"])

    async def test_large_read_is_bounded_and_marked_as_an_excerpt(self):
        class LargeRouter(EvidenceRouter):
            async def execute(self, name, args, role):
                return "界" * 100000
        client = Client([read_source(), PLAN])
        h = Harness(Session(), client, LargeRouter(), configured())
        await h.step("planner", h.conversation("planner", "Task"), 0, 2)
        h.ledger = parse_ledger(PLAN)
        payload = h.conversation("worker", "Task")[1]["content"]
        self.assertLessEqual(len(payload), 6600)
        self.assertIn('"excerpt": true', payload)
        self.assertIn("re-read", payload)

