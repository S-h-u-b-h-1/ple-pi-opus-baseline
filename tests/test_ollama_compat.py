"""Transport regressions for the explicitly selected local Ollama profile."""
import json
import os
import unittest
from unittest.mock import patch

import httpx

from harness import parse_ledger, parse_review
from model_client import ChatClient, ModelError
from test_harness import PLAN, PASS


TOOLS = [{"type": "function", "function": {"name": "read_file", "parameters": {"type": "object"}}}]


class OllamaCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    def client(self, handler, profile="ollama"):
        return ChatClient("https://model.test/v1", "synthetic-key", "qwen3.5:4b",
                          api_compatibility=profile, transport=httpx.MockTransport(handler))

    async def test_final_plan_and_review_survive_server_ignoring_tool_choice(self):
        for expected in (PLAN, PASS):
            seen = []

            async def handler(request):
                payload = json.loads(request.content)
                seen.append(payload)
                # Reproduce an endpoint which ignores unsupported tool_choice
                # and keeps choosing tools while definitions remain present.
                message = ({"content": "", "tool_calls": [{"id": "x", "type": "function",
                            "function": {"name": "read_file", "arguments": "{}"}}]}
                           if payload.get("tools") else {"content": expected})
                return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})

            legacy = await self.client(handler, "openai").complete([], TOOLS, max_tokens=2048,
                                                                  timeout=2, tool_choice="none")
            legacy_content = legacy["choices"][0]["message"]["content"]
            self.assertFalse(parse_ledger(legacy_content).valid)
            self.assertEqual(parse_review(legacy_content, parse_ledger(PLAN))["status"], "unknown")
            seen.clear()
            reply = await self.client(handler).complete([], TOOLS, max_tokens=2048,
                                                       timeout=2, tool_choice="none")
            content = reply["choices"][0]["message"]["content"]
            if expected == PLAN:
                self.assertTrue(parse_ledger(content).valid)
            else:
                self.assertEqual(parse_review(content, parse_ledger(PLAN))["status"], "pass")
            self.assertNotIn("tools", seen[0])
            self.assertNotIn("tool_choice", seen[0])
            self.assertEqual(seen[0]["max_tokens"], 2048)
            self.assertNotIn("max_completion_tokens", seen[0])
            self.assertEqual(seen[0]["reasoning_effort"], "none")

    async def test_inspection_retains_tools_thinking_and_output_cap(self):
        seen = []

        async def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]})

        await self.client(handler).complete([], TOOLS, max_tokens=512, timeout=2)
        self.assertEqual(seen[0]["tools"], TOOLS)
        self.assertEqual(seen[0]["reasoning_effort"], "high")
        self.assertEqual(seen[0]["max_tokens"], 512)
        self.assertNotIn("tool_choice", seen[0])

    async def test_required_tool_choice_rejected_before_request(self):
        async def handler(request):
            self.fail("Unsupported required choice must not reach network")

        client = self.client(handler)
        with self.assertRaisesRegex(ModelError, "required"):
            await client.complete([], TOOLS, max_tokens=100, timeout=2, tool_choice="required")
        self.assertEqual(client.request_count, 0)

    async def test_default_openai_profile_remains_unchanged(self):
        seen = []

        async def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]})

        await self.client(handler, "openai").complete([], TOOLS, max_tokens=100,
                                                     timeout=2, tool_choice="none")
        self.assertEqual(seen[0]["tools"], TOOLS)
        self.assertEqual(seen[0]["tool_choice"], "none")
        self.assertEqual(seen[0]["max_completion_tokens"], 100)
        self.assertEqual(seen[0]["reasoning_effort"], "high")
        self.assertNotIn("max_tokens", seen[0])

    async def test_profile_is_explicit_and_environment_cannot_select_it(self):
        env = {"MODEL_BASE_URL": "https://model.test/v1", "MODEL_API_KEY": "synthetic-key",
               "MODEL_NAME": "qwen3.5:4b", "API_COMPATIBILITY": "ollama"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(ChatClient.from_env().api_compatibility, "openai")
            self.assertEqual(ChatClient.from_env(api_compatibility="ollama").api_compatibility, "ollama")
        with self.assertRaises(ModelError):
            self.client(lambda request: None, "unknown")
