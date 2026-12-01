"""Replay the observed read-only/prose failure without any model or grader."""
import copy
import json
import unittest

from harness import Config, Harness, parse_ledger
from test_harness import Client, Session, Router, PLAN, PASS, FAIL, inspection, response


def write(content="computed draft"):
    return response(content, [{"id": "write", "type": "function", "function": {
        "name": "write_file", "arguments": '{"path":"/app/out.json","content":"{\\"force_N\\":42}"}'}}])


class ArtifactRouter(Router):
    def __init__(self):
        super().__init__()
        self.version = 0

    async def execute(self, name, args, role):
        if name == "write_file":
            self.version += 1
        return await super().execute(name, args, role)

    async def check_artifacts(self, paths):
        return {"ok": True, "files": [{"path": p, "sha256": str(self.version), "format_ok": True} for p in paths]}


class ExecutionGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_replay_receives_checkpoint_and_executes_write(self):
        class ReplayClient(Client):
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                if any("three tool batches" in str(m.get("content")) for m in messages):
                    return response("Written actual draft") if any(m.get("tool_call_id") == "write" for m in messages) else write()
                return inspection()
        client, router = ReplayClient([]), ArtifactRouter()
        h = Harness(Session(), client, router, Config(execution_guard=True))
        h.ledger = parse_ledger(PLAN)
        result = await h.step("worker", h.conversation("worker", "Task"), 0, 8)
        self.assertEqual(router.version, 1)
        self.assertEqual(result, "Written actual draft")
        self.assertEqual(h.calls, 5)

    async def test_prose_only_claim_is_not_accepted_without_checkpoint(self):
        client, router = Client(["Design complete", write(), "Actual draft written"]), ArtifactRouter()
        h = Harness(Session(), client, router, Config(execution_guard=True))
        h.ledger = parse_ledger(PLAN)
        result = await h.step("worker", h.conversation("worker", "Task"), 0, 6)
        self.assertEqual(result, "Actual draft written")
        self.assertEqual(router.version, 1)
        self.assertIn("missing, invalid or unchanged", client.requests[1][-1]["content"])

    async def test_invalid_ledger_still_triggers_checkpoint(self):
        class InvalidLedgerClient(Client):
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                checkpoint = any("three tool batches" in str(m.get("content")) for m in messages)
                if checkpoint:
                    return response("Draft written; ledger coverage remains unverified") if any(m.get("tool_call_id") == "write" for m in messages) else write()
                return inspection()
        client, router = InvalidLedgerClient([]), ArtifactRouter()
        h = Harness(Session(), client, router, Config(execution_guard=True))
        self.assertFalse(h.ledger.valid)
        await h.step("worker", h.conversation("worker", "Task"), 0, 6)
        self.assertEqual(router.version, 1)
        self.assertTrue(any("three tool batches" in str(m.get("content"))
                            for request in client.requests for m in request))
        self.assertFalse(h.ledger.valid)

    async def test_phase_ceiling_preserves_global_tokens(self):
        class ExpensiveClient(Client):
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                answer = inspection()
                answer["usage"] = {"prompt_tokens": 20000, "completion_tokens": 0}
                return answer
        client = ExpensiveClient([])
        h = Harness(Session(), client, Router(), Config(max_calls=20, max_total_tokens=120000))
        await h.step("worker", h.conversation("worker", "Task"), 0, 15, token_ceiling=60000)
        self.assertEqual(h.tokens, 60000)
        self.assertEqual(h.calls, 3)
        self.assertEqual(h.reason, "phase token reserve reached")
        self.assertEqual(h.config.max_total_tokens - h.tokens, 60000)

    async def test_repair_uses_fresh_history_and_still_requires_reinspection(self):
        marker = "OLD_EXPLORATION_NOT_FOR_REPLAY"
        class RepairClient(Client):
            def __init__(self):
                super().__init__([])
                self.reviews = 0
                self.repair_requests = []
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                role = messages[0]["content"]
                if role.startswith("Plan the"):
                    return response(PLAN)
                if role.startswith("Complete the"):
                    repair = any("Repair these observed gaps" in str(m.get("content")) for m in messages)
                    if repair:
                        self.repair_requests.append(copy.deepcopy(messages))
                    if any(m.get("tool_call_id") == "write" for m in messages):
                        return response("Actual output saved")
                    return write("repair" if repair else marker)
                if not any(m["role"] == "tool" for m in messages):
                    self.reviews += 1
                    return inspection()
                return response(FAIL if self.reviews == 1 else PASS)
        client, router = RepairClient(), ArtifactRouter()
        h = Harness(Session(), client, router, Config(max_calls=20, max_repairs=1, execution_guard=True))
        final = await h.run()
        self.assertEqual(router.version, 2)
        self.assertEqual(h.repairs, 1)
        self.assertIn("Independent review: pass", final)
        self.assertTrue(client.repair_requests)
        first_repair = json.dumps(client.repair_requests[0])
        self.assertNotIn(marker, first_repair)
        self.assertIn(Session.instruction, first_repair)
        self.assertIn("Force has wrong units", first_repair)
        self.assertEqual(client.reviews, 2)
