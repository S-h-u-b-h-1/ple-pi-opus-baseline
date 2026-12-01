"""JSON finalization is local-only; parsing and inspection gates stay strict."""
import json
import unittest

import httpx

from harness import Harness, parse_ledger, parse_review
from model_client import ChatClient, ModelError
from test_harness import PLAN, PASS, Session, Router
from test_ollama_compat import TOOLS


class JSONFinalTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_and_verifier_only_constrain_final_reply(self):
        class ToolRouter(Router):
            def definitions(self, role):
                return TOOLS

        for role, final in (("planner", PLAN), ("verifier", PASS)):
            seen = []

            async def handler(request):
                p = json.loads(request.content)
                seen.append(p)
                if p.get("tools"):
                    message = {"content": "", "tool_calls": [{"id": "i", "type": "function",
                               "function": {"name": "read_file", "arguments": '{"path":"/app/out.json"}'}}]}
                else:
                    # A server respecting JSON mode gives structured evidence;
                    # text-only finalization by itself can still produce prose.
                    message = {"content": final if p.get("response_format") == {"type": "json_object"} else "done"}
                return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}],
                                              "usage": {"prompt_tokens": 100, "completion_tokens": 50}})

            client = ChatClient("https://model.test/v1", "synthetic", "qwen3.5:4b",
                                api_compatibility="ollama", transport=httpx.MockTransport(handler))
            h = Harness(Session(), client, ToolRouter())
            result = await h.step(role, h.conversation(role, "Task"), 0, 2)
            self.assertEqual(h.calls, 2)
            self.assertNotIn("response_format", seen[0])
            self.assertIn("tools", seen[0])
            self.assertEqual(seen[1]["response_format"], {"type": "json_object"})
            self.assertNotIn("tools", seen[1])
            self.assertEqual(h.phase_tool_calls, 1)
            if role == "planner":
                self.assertTrue(parse_ledger(result).valid)
            else:
                self.assertEqual(parse_review(result, parse_ledger(PLAN))["status"], "pass")

    async def test_worker_summary_remains_free_text(self):
        seen = []

        async def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "Draft delivered"}, "finish_reason": "stop"}]})

        client = ChatClient("https://model.test/v1", "synthetic", "qwen3.5:4b",
                            api_compatibility="ollama", transport=httpx.MockTransport(handler))
        h = Harness(Session(), client, Router())
        result = await h.step("worker", h.conversation("worker", "Task"), 0, 1)
        self.assertEqual(result, "Draft delivered")
        self.assertNotIn("response_format", seen[0])

    async def test_json_mode_does_not_turn_empty_objects_into_passes(self):
        self.assertFalse(parse_ledger("{}").valid)
        self.assertEqual(parse_review("{}", parse_ledger(PLAN))["status"], "unknown")
        self.assertEqual(parse_review(PASS, parse_ledger("{}"))["status"], "unknown")

    async def test_json_format_rejected_for_default_profile_or_active_tools(self):
        async def handler(request):
            self.fail("Invalid format combination must not reach endpoint")

        for profile, choice in (("openai", "none"), ("ollama", "auto")):
            client = ChatClient("https://model.test/v1", "synthetic", "qwen3.5:4b",
                                api_compatibility=profile, transport=httpx.MockTransport(handler))
            with self.assertRaises(ModelError):
                await client.complete([], TOOLS, max_tokens=100, timeout=2,
                                      tool_choice=choice, response_format={"type": "json_object"})
            self.assertEqual(client.request_count, 0)
