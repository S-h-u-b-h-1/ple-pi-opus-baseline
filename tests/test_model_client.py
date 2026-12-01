"""Synthetic transport tests; these are not PLE benchmark results."""

import asyncio
import copy
import json
import os
import unittest
from unittest.mock import patch

import httpx

from model_client import ChatClient, ContextFullError, ModelError, ModelTimeoutError, marked


def answer(**extras):
    return {
        "choices": [{"message": {"role": "assistant", "content": "ready"},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3}, **extras,
    }


class ConfigurationTests(unittest.TestCase):
    def test_no_silent_public_endpoint_fallback(self):
        with patch.dict(os.environ, {"MODEL_NAME": "gemini-test", "MODEL_API_KEY": "secret"}, clear=True):
            with self.assertRaisesRegex(ModelError, "BASE_URL"):
                ChatClient.from_env()

    def test_environment_model_priority(self):
        env = {"MODEL_NAME": "claude-opus-5-5", "MODEL_BASE_URL": "https://model.test/v1",
               "MODEL_API_KEY": "test-key", "OPENAI_BASE_URL": "https://ignored.test/v1",
               "OPENAI_API_KEY": "ignored-key"}
        with patch.dict(os.environ, env, clear=True):
            client = ChatClient.from_env()
        self.assertEqual(client.base_url, "https://model.test/v1")
        self.assertEqual(client.reasoning_effort, "max")
        self.assertEqual(client._api_key, "test-key")

    def test_openai_aliases(self):
        env = {"MODEL_NAME": "gemini-4-carbon", "OPENAI_BASE_URL": "http://localhost:4000/v1",
               "OPENAI_API_KEY": "test-key"}
        with patch.dict(os.environ, env, clear=True):
            client = ChatClient.from_env()
        self.assertEqual(client.reasoning_effort, "high")

    def test_invalid_url_does_not_echo_secret(self):
        for url in ("file:///tmp/key", "https://user:SECRET@model.test/v1", "https://model.test/?key=SECRET"):
            with self.subTest(url=url), self.assertRaises(ModelError) as caught:
                ChatClient(url, "SECRET", "model")
            self.assertNotIn("SECRET", str(caught.exception))

    def test_cache_marks_do_not_mutate_history_or_signatures(self):
        messages = [
            {"role": "system", "content": "private task"},
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": "a", "extra_content": {"google": {"thought_signature": "sig"}}}]},
            {"role": "tool", "tool_call_id": "a", "content": "result"},
        ]
        original = copy.deepcopy(messages)
        sent = marked(messages, "claude-opus-5-5")
        self.assertEqual(messages, original)
        self.assertEqual(sent[1], original[1])
        self.assertEqual(sent[0]["content"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(sent[2]["content"][0]["cache_control"], {"type": "ephemeral"})
        self.assertIs(marked(messages, "gemini-4-carbon"), messages)


class TransportTests(unittest.IsolatedAsyncioTestCase):
    def client(self, handler, **kwargs):
        return ChatClient("https://model.test/v1", "SECRET", "gemini-4-carbon",
                          transport=httpx.MockTransport(handler), retry_delays=(0, 0), **kwargs)

    async def ask(self, client, **kwargs):
        params = {"max_tokens": 100, "timeout": 2, **kwargs}
        return await client.complete([{"role": "user", "content": "PRIVATE"}], [], **params)

    async def test_raw_message_signatures_and_usage_are_preserved(self):
        response = answer(extra="preserved")
        response["choices"][0]["message"]["tool_calls"] = [{
            "id": "x", "type": "function", "function": {"name": "bash", "arguments": "{}"},
            "extra_content": {"google": {"thought_signature": "opaque-signature"}},
        }]
        seen = []

        async def handler(request):
            seen.append(request)
            return httpx.Response(200, json=response)

        client = self.client(handler)
        self.assertEqual(await self.ask(client), response)
        request = seen[0]
        self.assertEqual(str(request.url), "https://model.test/v1/chat/completions")
        self.assertEqual(request.headers["authorization"], "Bearer SECRET")
        payload = json.loads(request.content)
        self.assertEqual(payload["max_completion_tokens"], 100)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("tools", payload)
        self.assertEqual(client.request_count, 1)

    async def test_tool_choice_and_cache_payload(self):
        seen = []
        async def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json=answer())
        client = ChatClient("https://model.test/v1", "SECRET", "claude-opus-5-5",
                            transport=httpx.MockTransport(handler))
        tools = [{"type": "function", "function": {"name": "read_file"}}]
        await client.complete([{"role": "user", "content": "PRIVATE"}], tools,
                              max_tokens=100, timeout=2, tool_choice="none")
        self.assertEqual(seen[0]["tool_choice"], "none")
        self.assertEqual(seen[0]["reasoning_effort"], "max")
        self.assertEqual(seen[0]["messages"][0]["content"][0]["cache_control"], {"type": "ephemeral"})

    async def test_429_then_503_then_success(self):
        statuses = iter([429, 503, 200])
        async def handler(request):
            return httpx.Response(next(statuses), json=answer())
        client = self.client(handler)
        await self.ask(client)
        self.assertEqual(client.last_attempts, 3)

    async def test_retry_exhaustion_does_not_leak_body(self):
        async def handler(request):
            return httpx.Response(503, text="SECRET PRIVATE")
        client = self.client(handler)
        with self.assertRaises(ModelError) as caught:
            await self.ask(client)
        self.assertEqual(str(caught.exception), "Model HTTP 503")
        self.assertEqual(client.request_count, 3)

    async def test_remaining_attempt_budget_prevents_extra_retries(self):
        async def handler(request):
            return httpx.Response(429, text="PRIVATE")
        client = self.client(handler)
        with self.assertRaises(ModelError):
            await self.ask(client, max_attempts=1)
        self.assertEqual(client.request_count, 1)
        with self.assertRaises(ModelError):
            await self.ask(client, max_attempts=2)
        self.assertEqual(client.last_attempts, 2)
        self.assertEqual(client.request_count, 3)

    async def test_response_body_size_is_bounded(self):
        async def handler(request):
            return httpx.Response(200, content=b"x" * 101)
        client = self.client(handler)
        with patch("model_client.MAX_RESPONSE_BYTES", 100):
            with self.assertRaisesRegex(ModelError, "size limit"):
                await self.ask(client)
        self.assertEqual(client.request_count, 1)

    async def test_400_is_not_retried_and_context_error_is_typed(self):
        for body, error_type in [("bad request PRIVATE SECRET", ModelError),
                                 ("maximum context length exceeded PRIVATE", ContextFullError)]:
            with self.subTest(body=body):
                async def handler(request):
                    return httpx.Response(400, text=body)
                client = self.client(handler)
                with self.assertRaises(error_type) as caught:
                    await self.ask(client)
                self.assertEqual(client.request_count, 1)
                self.assertNotIn("PRIVATE", str(caught.exception))
                self.assertEqual(caught.exception.status_code, 400)

    async def test_network_exception_retried_without_leaking_exception(self):
        calls = 0
        async def handler(request):
            nonlocal calls
            calls += 1
            if calls < 2:
                raise httpx.ConnectError("PRIVATE SECRET", request=request)
            return httpx.Response(200, json=answer())
        client = self.client(handler)
        await self.ask(client)
        self.assertEqual(calls, 2)

    async def test_redirects_are_never_followed(self):
        async def handler(request):
            return httpx.Response(307, headers={"Location": "https://other.test/"})
        client = self.client(handler)
        with self.assertRaisesRegex(ModelError, "307"):
            await self.ask(client)
        self.assertEqual(client.request_count, 1)

    async def test_total_deadline_cancels_active_transport(self):
        stopped = asyncio.Event()
        async def handler(request):
            try:
                await asyncio.sleep(10)
            finally:
                stopped.set()
        client = self.client(handler)
        started = asyncio.get_running_loop().time()
        with self.assertRaises(ModelTimeoutError):
            await self.ask(client, timeout=0.02)
        self.assertTrue(stopped.is_set())
        self.assertLess(asyncio.get_running_loop().time() - started, 0.5)

    async def test_external_cancellation_propagates(self):
        entered, stopped = asyncio.Event(), asyncio.Event()
        async def handler(request):
            entered.set()
            try:
                await asyncio.sleep(10)
            finally:
                stopped.set()
        task = asyncio.create_task(self.ask(self.client(handler)))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stopped.is_set())

    async def test_retry_delay_cannot_outlive_deadline(self):
        async def handler(request):
            return httpx.Response(429, text="private")
        client = ChatClient("https://model.test/v1", "SECRET", "model",
                            transport=httpx.MockTransport(handler), retry_delays=(10,))
        with self.assertRaises(ModelTimeoutError):
            await self.ask(client, timeout=0.1)
        self.assertEqual(client.request_count, 1)

    async def test_invalid_response_rejected_without_body(self):
        for body in (b"PRIVATE-not-json", b"[]", b'{"choices": []}'):
            with self.subTest(body=body):
                async def handler(request):
                    return httpx.Response(200, content=body)
                client = self.client(handler)
                with self.assertRaises(ModelError) as caught:
                    await self.ask(client)
                self.assertNotIn("PRIVATE", str(caught.exception))
                self.assertEqual(client.request_count, 1)

    async def test_invalid_request_rejected_before_network(self):
        async def handler(request):
            self.fail("Network called for invalid request")
        client = self.client(handler)
        with self.assertRaises(ModelError):
            await client.complete([{"role": "user", "content": "\ud800"}], [], max_tokens=1, timeout=1)
        self.assertEqual(client.request_count, 0)


if __name__ == "__main__":
    unittest.main()
