"""Synthetic invariants; these tests are not PLE task scores."""
import asyncio
import copy
import json
import unittest

from harness import Config, Harness, explicit_outputs, inspection_succeeded, parse_ledger, parse_review, playbook, request_allowance, solve, trim_context


PLAN = json.dumps({"requirements": [{"id": "R1", "path": "/app/out.json", "format": "json",
    "criteria": ["Contains computed force with units"], "sources": ["input.csv cell B2"],
    "mandatory": True}], "method": "Compute and independently check units."})
PASS = json.dumps({"status": "pass", "checked_requirements": ["R1"], "findings": []})
FAIL = json.dumps({"status": "fail", "checked_requirements": ["R1"], "findings": [
    {"requirement_id": "R1", "path": "/app/out.json", "severity": "error",
     "evidence": "Force has wrong units", "repair": "Convert to N"}]})


def response(content, calls=None, **extra):
    msg = {"role": "assistant", "content": content, **extra}
    if calls:
        msg["tool_calls"] = calls
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


def inspection():
    return response("", [{"id": "inspect-1", "type": "function", "function": {
        "name": "read_file", "arguments": json.dumps({"path": "/app/out.json"})}}],
        reasoning_content="provider reasoning", thought_signature="opaque-signature")


class Session:
    instruction = "Compute force from the supplied measurements and produce /app/out.json."
    workdir = "/app"
    final_message = ""
    def __init__(self):
        self.logs, self.usages = [], []
    def time_left(self):
        return None
    async def log(self, msg):
        self.logs.append(msg)
    async def usage(self, *args):
        self.usages.append(args)


class Client:
    model = "synthetic-model"
    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
    async def complete(self, messages, tools, **kw):
        self.requests.append(copy.deepcopy(messages))
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, dict) else response(answer)


class Router:
    def __init__(self, hashes=None, ok=True):
        self.hashes = list(hashes or [])
        self.ok, self.calls = ok, []
    def definitions(self, role):
        return []
    async def execute(self, name, args, role):
        self.calls.append((name, args, role))
        return '{"force_N": 42}'
    async def check_artifacts(self, paths):
        digest = self.hashes.pop(0) if self.hashes else "stable"
        return {"ok": self.ok, "files": [{"path": p, "sha256": digest, "format_ok": self.ok} for p in paths]}


class SchemaTests(unittest.TestCase):
    def test_exact_outputs_and_task_specific_checks(self):
        instruction = ("Produce /app/output/model.ifc. Read source /app/files/site.csv. "
                       "Save /filesystem/output/submission.zip.")
        self.assertEqual(explicit_outputs(instruction),
                         ["/app/output/model.ifc", "/filesystem/output/submission.zip"])
        self.assertIn("complete first native model", playbook(instruction))
        relative = ("Read source agent_view.json and starter submission/model.ifc. "
                    "Expected output: submit submission/model.ifc as a complete IFC4 site.")
        self.assertEqual(explicit_outputs(relative, "/app/files/project"),
                         ["/app/files/project/submission/model.ifc"])

    def test_entry_enables_execution_guard(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"EXECUTION_GUARD": "1"}):
            self.assertTrue(Config.from_env().execution_guard)

    def test_valid_ledger_and_review(self):
        ledger = parse_ledger(PLAN)
        self.assertTrue(ledger.valid)
        self.assertEqual(ledger.paths, ["/app/out.json"])
        self.assertEqual(parse_review(PASS, ledger)["status"], "pass")

    def test_empty_and_malformed_review_cannot_pass(self):
        ledger = parse_ledger(PLAN)
        for text in ("", "PASS", "{}", "[]", '{"status":"pass"}'):
            with self.subTest(text=text):
                self.assertEqual(parse_review(text, ledger)["status"], "unknown")

    def test_malformed_fences_fail_closed_and_valid_fences_still_parse(self):
        ledger = parse_ledger(PLAN)
        for text in ("```", "```json```", "```\n```", "```json\nnot JSON\n```"):
            with self.subTest(text=text):
                self.assertFalse(parse_ledger(text).valid)
                self.assertEqual(parse_review(text, ledger)["status"], "unknown")
        self.assertTrue(parse_ledger("```json\n" + PLAN + "\n```").valid)
        self.assertEqual(parse_review("```json\n" + PASS + "\n```", ledger)["status"], "pass")

    def test_missing_requirement_is_not_pass(self):
        text = json.dumps({"status": "pass", "checked_requirements": [], "findings": []})
        result = parse_review(text, parse_ledger(PLAN))
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["findings"][0]["requirement_id"], "R1")

    def test_duplicate_requirement_invalidates_ledger(self):
        data = json.loads(PLAN)
        data["requirements"] *= 2
        self.assertFalse(parse_ledger(json.dumps(data)).valid)

    def test_context_trimming_preserves_signature_and_pairs(self):
        messages = [{"role": "system", "content": "Original instruction"},
                    inspection()["choices"][0]["message"],
                    {"role": "tool", "tool_call_id": "inspect-1", "content": "x" * 20000},
                    {"role": "assistant", "content": "Next"},
                    {"role": "user", "content": "Continue"}]
        before = copy.deepcopy(messages[1])
        self.assertTrue(trim_context(messages, 4000))
        self.assertEqual(messages[1], before)
        self.assertEqual(messages[2]["tool_call_id"], "inspect-1")
        self.assertLess(len(messages[2]["content"]), 2200)

    def test_old_images_removed_but_latest_image_preserved(self):
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 20000}}
        messages = [{"role": "user", "content": [copy.deepcopy(image)]},
                    {"role": "assistant", "content": "reasoning", "signature": "keep"},
                    {"role": "user", "content": [copy.deepcopy(image)]}]
        self.assertTrue(trim_context(messages, 2000))
        self.assertEqual(messages[0]["content"][0]["type"], "text")
        self.assertEqual(messages[-1]["content"][0], image)
        self.assertEqual(messages[1]["signature"], "keep")

    def test_image_budget_uses_allowance_not_base64_token_count(self):
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 100000}}
        amount = request_allowance([{"role": "user", "content": [image]}], [])
        self.assertGreater(amount, 16000)
        self.assertLess(amount, 17000)

    def test_failed_and_empty_bash_are_not_inspections(self):
        for result in ('error: unavailable', '{"exit_code":1,"output":"failed"}',
                       '{"exit_code":0,"output":""}',
                       '{"exit_code":0,"output":"partial","truncated":true}'):
            self.assertFalse(inspection_succeeded("bash", result))
        self.assertTrue(inspection_succeeded("bash", '{"exit_code":0,"output":"42 N"}'))


class HarnessTests(unittest.IsolatedAsyncioTestCase):
    async def test_phase_ceiling_reserves_final_structured_answer(self):
        class BusyPlanner(Client):
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(kw))
                return response(PLAN) if kw["tool_choice"] == "none" else inspection()
        client = BusyPlanner([])
        h = Harness(Session(), client, Router())
        result = await h.step("planner", h.conversation("planner", "Task"), 0, 3)
        self.assertTrue(parse_ledger(result).valid)
        self.assertEqual(h.calls, 3)
        self.assertEqual([x["tool_choice"] for x in client.requests], ["auto", "auto", "none"])
        self.assertEqual(client.requests[0]["max_attempts"], 2)

    async def test_long_repair_keeps_inspection_and_verdict_requests(self):
        class RepairClient(Client):
            def __init__(self):
                super().__init__([])
                self.worker_runs = self.reviews = 0
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                role = messages[0]["content"]
                if role.startswith("Plan the"):
                    return response(PLAN)
                if role.startswith("Complete the"):
                    if self.worker_runs == 0:
                        self.worker_runs += 1
                        return response("Initial draft")
                    return response("Repaired draft") if kw["tool_choice"] == "none" else inspection()
                if not any(m["role"] == "tool" for m in messages):
                    self.reviews += 1
                    return inspection()
                return response(FAIL if self.reviews == 1 else PASS)
        h = Harness(Session(), RepairClient(), Router(), Config(max_calls=12, max_repairs=1))
        final = await h.run()
        self.assertEqual(h.repairs, 1)
        self.assertEqual(h.calls, 12)
        self.assertIn("Independent review: pass", final)

    async def test_busy_first_review_leaves_repair_and_fresh_review(self):
        class BusyReviewer(Client):
            def __init__(self):
                super().__init__([])
                self.repaired = False
            async def complete(self, messages, tools, **kw):
                self.requests.append(copy.deepcopy(messages))
                role = messages[0]["content"]
                if role.startswith("Plan the"):
                    return response(PLAN)
                if role.startswith("Complete the"):
                    if len(messages) > 2:
                        self.repaired = True
                    return response("Draft")
                if self.repaired:
                    return response(PASS) if any(m["role"] == "tool" for m in messages) else inspection()
                return response(FAIL) if kw["tool_choice"] == "none" else inspection()
        h = Harness(Session(), BusyReviewer(), Router(), Config(max_calls=12, max_repairs=1))
        final = await h.run()
        self.assertEqual(h.repairs, 1)
        self.assertLessEqual(h.calls, 12)
        self.assertIn("Independent review: pass", final)

    async def test_malformed_fenced_plan_does_not_prevent_worker_delivery(self):
        session, client = Session(), Client(["```json```", "Created draft", inspection(), PASS])
        final = await solve(session, client, Router(), Config(max_repairs=0))
        self.assertIn("Created draft", final)
        self.assertIn("Independent review: unknown", final)
        self.assertIn("requirement ledger was not valid", final)
        self.assertEqual(len(client.requests), 4)

    async def test_malformed_fenced_review_enters_bounded_repair(self):
        client = Client([PLAN, "Created draft", inspection(), "```",
                         "Repaired draft", inspection(), PASS])
        harness = Harness(Session(), client, Router(), Config(max_repairs=1))
        final = await harness.run()
        self.assertEqual(harness.repairs, 1)
        self.assertEqual(len(client.requests), 7)
        self.assertIn("Repaired draft", final)
        self.assertIn("Independent review: pass", final)
        repair_request = client.requests[4][-1]["content"]
        self.assertIn("empty or malformed evidence", repair_request)

    async def test_valid_review_and_stable_artifacts(self):
        session, router = Session(), Router()
        client = Client([PLAN, "Created /app/out.json", inspection(), PASS])
        final = await solve(session, client, router)
        self.assertIn("Independent review: pass", final)
        self.assertIn("artifact checks and independent model review passed", final)
        self.assertEqual(len(session.usages), 4)
        self.assertNotIn(session.instruction, "\n".join(session.logs))
        self.assertNotIn("input.csv", "\n".join(session.logs))

    async def test_claimed_pass_without_inspection_is_unknown(self):
        session, client = Session(), Client([PLAN, "Created draft", PASS])
        final = await solve(session, client, Router(), Config(max_repairs=0))
        self.assertIn("Independent review: unknown", final)
        self.assertIn("did not inspect", final)

    async def test_failed_read_then_pass_is_unknown(self):
        class FailedRouter(Router):
            async def execute(self, name, args, role):
                return "error: file not found"
        final = await solve(Session(), Client([PLAN, "Draft", inspection(), PASS]),
                            FailedRouter(), Config(max_repairs=0))
        self.assertIn("Independent review: unknown", final)
        self.assertIn("did not inspect", final)

    async def test_no_progress_stops_repairs(self):
        session = Session()
        client = Client([PLAN, "Created draft", inspection(), FAIL,
                         "Repaired draft", inspection(), FAIL])
        h = Harness(session, client, Router())
        final = await h.run()
        self.assertEqual(h.repairs, 1)
        self.assertIn("unchanged findings and artifact hashes", final)
        self.assertIn("Force has wrong units", final)

    async def test_hash_change_invalidates_pass(self):
        session = Session()
        router = Router(["before", "after"])
        final = await solve(session, Client([PLAN, "Draft", inspection(), PASS]), router,
                            Config(max_repairs=0))
        self.assertIn("Independent review: unknown", final)
        self.assertIn("hashes are stale", final)

    async def test_invalid_artifact_cannot_pass(self):
        final = await solve(Session(), Client([PLAN, "Draft", inspection(), PASS]),
                            Router(ok=False), Config(max_repairs=0))
        self.assertIn("Independent review: unknown", final)
        self.assertIn("format checks did not all pass", final)

    async def test_call_budget_and_unverified_draft(self):
        session = Session()
        client = Client([PLAN, "Created draft"])
        final = await solve(session, client, Router(), Config(max_calls=2))
        self.assertEqual(len(client.requests), 2)
        self.assertIn("budget exhausted before independent review", final)
        self.assertIn("Independent review: unknown", final)

    async def test_exception_body_does_not_leak_to_logs(self):
        session = Session()
        final = await solve(session, Client([RuntimeError("SECRET TASK AND API KEY")]),
                            Router(), Config(max_calls=1))
        self.assertNotIn("SECRET", "\n".join(session.logs))
        self.assertNotIn("SECRET", final)

    async def test_token_preflight_stops_before_request(self):
        client = Client([])
        final = await solve(Session(), client, Router(), Config(max_total_tokens=1))
        self.assertEqual(client.requests, [])
        self.assertIn("Independent review: unknown", final)

    async def test_cancellation_preserves_incomplete_summary(self):
        session = Session()
        with self.assertRaises(asyncio.CancelledError):
            await solve(session, Client([asyncio.CancelledError()]), Router())
        self.assertIn("cancelled", session.final_message)
        self.assertIn("Independent review: unknown", session.final_message)

    async def test_tool_result_replay_preserves_provider_signature(self):
        client = Client([PLAN, "Draft", inspection(), PASS])
        await solve(Session(), client, Router())
        assistant = client.requests[-1][-2]
        self.assertEqual(assistant["thought_signature"], "opaque-signature")
        self.assertEqual(client.requests[-1][-1]["tool_call_id"], "inspect-1")

    async def test_images_follow_all_tool_results(self):
        class ImageRouter(Router):
            async def execute(self, name, args, role):
                if name == "read_image":
                    return {"path": args["path"], "_image": {
                        "type": "image_url", "image_url": {"url": "data:image/png;base64,AAA="}}}
                return await super().execute(name, args, role)
        calls = [{"id": "image", "type": "function", "function": {
                    "name": "read_image", "arguments": '{"path":"/app/drawing.png"}'}},
                 {"id": "text", "type": "function", "function": {
                    "name": "read_file", "arguments": '{"path":"/app/out.json"}'}}]
        client = Client([PLAN, "Draft", response("", calls), PASS])
        final = await solve(Session(), client, ImageRouter())
        replay = client.requests[-1]
        self.assertEqual([m["role"] for m in replay[-4:]], ["assistant", "tool", "tool", "user"])
        self.assertEqual(replay[-1]["content"][1]["type"], "image_url")
        self.assertNotIn("base64", replay[-3]["content"])
        self.assertIn("Independent review: pass", final)

    async def test_http_retries_count_toward_global_budget(self):
        class RetryClient(Client):
            request_count = 0
            async def complete(self, messages, tools, **kw):
                allowed = kw["max_attempts"]
                used = min(3, allowed)
                self.request_count += used
                return await super().complete(messages, tools, **kw)
        client = RetryClient([PLAN, "Draft", inspection(), PASS])
        h = Harness(Session(), client, Router(), Config(max_calls=8, max_repairs=0))
        final = await h.run()
        self.assertLessEqual(client.request_count, 8)
        self.assertEqual(h.calls, client.request_count)
        self.assertIn("Independent review", final)

    async def test_artifact_checks_batch_large_ledger(self):
        data = json.loads(PLAN)
        base = data["requirements"][0]
        data["requirements"] = [{**base, "id": f"R{i}", "path": f"/app/out{i}.json"} for i in range(65)]
        class BatchRouter(Router):
            def __init__(self):
                super().__init__()
                self.batch_sizes = []
            async def check_artifacts(self, paths):
                self.batch_sizes.append(len(paths))
                if len(paths) > 32:
                    raise ValueError("too many paths")
                return await super().check_artifacts(paths)
        router = BatchRouter()
        h = Harness(Session(), Client([]), router)
        h.ledger = parse_ledger(json.dumps(data))
        result = await h.mechanical_check()
        self.assertTrue(result["ok"])
        self.assertEqual(router.batch_sizes, [32, 32, 1])
        self.assertEqual(len(result["files"]), 65)

    async def test_unchanged_starter_fails_artifact_gate(self):
        h = Harness(Session(), Client([]), Router(), Config(execution_guard=True))
        h.ledger = parse_ledger(PLAN)
        h.initial_artifacts = await h.mechanical_check()
        report = await h.mechanical_check()
        self.assertFalse(report["ok"])
        self.assertEqual(report["unchanged_from_start"], ["/app/out.json"])

    async def test_application_work_does_not_require_invented_file(self):
        data = json.loads(PLAN)
        data["requirements"][0]["path"] = ""
        data["requirements"][0]["format"] = "application object"
        h = Harness(Session(), Client([]), Router())
        h.ledger = parse_ledger(json.dumps(data))
        result = await h.mechanical_check()
        self.assertTrue(result["ok"])
        self.assertTrue(result["requires_application_review"])
        self.assertEqual(result["files"], [])


if __name__ == "__main__":
    unittest.main()
