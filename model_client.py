"""Deadline-bounded OpenAI-compatible transport for the PLE model gateway.

Prompt cache placement and model effort defaults follow Google's Apache-2.0
PLE plan-verify example. This client logs neither prompts nor response bodies.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import os
import re
import time
from urllib.parse import urlsplit

import httpx


CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)", re.I
)
MAX_RESPONSE_BYTES = 32 * 1024 * 1024


class ModelError(RuntimeError):
    """A sanitized provider error safe to include in metadata-only logs."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class ContextFullError(ModelError):
    """The caller may trim context and make a changed request."""


class ModelTimeoutError(ModelError):
    """The total call/retry budget expired."""


def marked(messages: list[dict], model: str) -> list[dict]:
    """Copy Claude cache marks without mutating history or thought signatures."""
    if "claude" not in model.lower() or not messages:
        return messages
    result = copy.deepcopy(messages)
    for i in {0, len(result) - 1}:
        content = result[i].get("content")
        if isinstance(content, str) and content:
            result[i]["content"] = [{
                "type": "text", "text": content,
                "cache_control": {"type": "ephemeral"},
            }]
        elif isinstance(content, list):
            for part in reversed(content):
                if isinstance(part, dict) and part.get("type") == "text":
                    part["cache_control"] = {"type": "ephemeral"}
                    break
    return result


class ChatClient:
    """One provider, with each complete call closing its own HTTP resources.

    `timeout` bounds the *entire* operation, including requests and retries.
    `request_count` includes failed/retried HTTP attempts; `last_attempts` is
    reset for each call. There are no hidden SDK retries or background threads.
    """

    def __init__(
        self, base_url: str, api_key: str, model: str, *,
        reasoning_effort: str | None = None,
        api_compatibility: str = "openai",
        retry_delays: tuple[float, ...] = (1, 2, 4, 8, 16),
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        try:
            parsed = urlsplit(base_url)
            valid = (
                parsed.scheme in {"http", "https"} and parsed.hostname
                and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment
            )
            _ = parsed.port
        except ValueError:
            valid = False
        if not valid:
            raise ModelError("Model endpoint is not a valid HTTP(S) base URL")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ModelError("Model API key is missing")
        if not isinstance(model, str) or not model.strip():
            raise ModelError("MODEL_NAME is missing")
        if any(not math.isfinite(d) or d < 0 for d in retry_delays):
            raise ModelError("Retry delays must be finite and nonnegative")
        if api_compatibility not in {"openai", "ollama"}:
            raise ModelError("Unsupported API compatibility profile")
        self.api_compatibility = api_compatibility
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model = model
        self.reasoning_effort = reasoning_effort or (
            "max" if any(x in model.lower() for x in
                         ("claude", "glm", "gpt-6", "deepseek-v4")) else "high"
        )
        if self.reasoning_effort not in {"none", "minimal", "low", "medium", "high", "max"}:
            raise ModelError("Unsupported reasoning effort")
        self.retry_delays = tuple(retry_delays)
        self.transport = transport
        self.request_count = 0
        self.last_attempts = 0

    @classmethod
    def from_env(cls, *, api_compatibility: str = "openai") -> "ChatClient":
        """Require evaluator/local configuration; never choose another endpoint."""
        base = os.environ.get("MODEL_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
        key = os.environ.get("MODEL_API_KEY") or os.environ.get("OPENAI_API_KEY")
        model = os.environ.get("MODEL_NAME")
        if not base:
            raise ModelError("MODEL_BASE_URL or OPENAI_BASE_URL is required")
        if not key:
            raise ModelError("MODEL_API_KEY or OPENAI_API_KEY is required")
        if not model:
            raise ModelError("MODEL_NAME is required")
        return cls(base, key, model, reasoning_effort=os.environ.get("REASONING_EFFORT"),
                   api_compatibility=api_compatibility)

    async def complete(
        self, messages: list[dict], tools: list[dict], *,
        max_tokens: int, timeout: float, tool_choice: str = "auto",
        max_attempts: int | None = None,
        response_format: dict | None = None,
    ) -> dict:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
            raise ModelError("max_tokens must be a positive integer")
        if not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ModelTimeoutError("Model request has no time budget")
        if tool_choice not in {"auto", "none", "required"}:
            raise ModelError("Unsupported tool choice")
        if self.api_compatibility == "ollama" and tool_choice == "required":
            raise ModelError("Ollama does not support required tool choice")
        if response_format is not None and (
            self.api_compatibility != "ollama"
            or response_format != {"type": "json_object"}
            or tool_choice != "none"
        ):
            raise ModelError("JSON output requires an Ollama final response without tools")
        if max_attempts is not None and (
            isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1
        ):
            raise ModelError("max_attempts must be a positive integer")
        attempts = min(max_attempts or len(self.retry_delays) + 1, len(self.retry_delays) + 1)
        if "gemini" in self.model.lower() and max_tokens > 65536:
            raise ModelError("Gemini max_tokens exceeds supported maximum")
        payload = {
            "model": self.model,
            "messages": marked(messages, self.model),
            "reasoning_effort": self.reasoning_effort,
            ("max_tokens" if self.api_compatibility == "ollama" else "max_completion_tokens"): max_tokens,
        }
        if self.api_compatibility == "ollama":
            # Ollama ignores tool_choice. Withhold definitions when a phase
            # must finish, and reserve the bounded output for its final answer.
            if tools and tool_choice != "none":
                payload["tools"] = tools
            if tool_choice == "none":
                payload["reasoning_effort"] = "none"
        elif tools:
            payload.update(tools=tools, tool_choice=tool_choice)
        if response_format is not None:
            payload["response_format"] = dict(response_format)
        # Validate before touching the network. Avoid exception representations
        # that may contain unencodable task text or private request values.
        try:
            json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            raise ModelError("Model request is not valid UTF-8 JSON") from None
        self.last_attempts = 0
        try:
            async with asyncio.timeout(timeout):
                return await self._complete(payload, timeout, attempts)
        except TimeoutError:
            raise ModelTimeoutError("Model request deadline exceeded") from None

    async def _complete(self, payload: dict, timeout: float, max_attempts: int) -> dict:
        deadline = time.monotonic() + timeout
        delays = iter(self.retry_delays)
        async with httpx.AsyncClient(
            transport=self.transport,
            follow_redirects=False,
            timeout=httpx.Timeout(min(timeout, 1790)),
        ) as client:
            while True:
                self.last_attempts += 1
                self.request_count += 1
                failure: ModelError | None = None
                try:
                    async with client.stream(
                        "POST", self.base_url + "/chat/completions",
                        headers={"Authorization": "Bearer " + self._api_key},
                        json=payload,
                    ) as response:
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                                raise ModelError("Model response exceeds size limit")
                            body.extend(chunk)
                        status = response.status_code
                    if status == 400 and CONTEXT_FULL.search(body.decode("utf-8", "replace")):
                        raise ContextFullError("Model context limit exceeded", status)
                    if status == 408 or status == 429 or 500 <= status <= 599:
                        failure = ModelError(f"Model HTTP {status}", status)
                    elif not 200 <= status <= 299:
                        raise ModelError(f"Model HTTP {status}", status)
                    else:
                        try:
                            result = json.loads(body)
                        except (ValueError, UnicodeError):
                            raise ModelError("Model returned invalid JSON") from None
                        if not isinstance(result, dict):
                            raise ModelError("Model returned a non-object response")
                        choices = result.get("choices")
                        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                            raise ModelError("Model response is missing choices")
                        if not isinstance(choices[0].get("message"), dict):
                            raise ModelError("Model response is missing a message")
                        # Return all provider fields, including thought signatures,
                        # finish reason and usage, without schema coercion.
                        return result
                except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
                    failure = ModelError(f"Model transport {type(exc).__name__}")
                except httpx.HTTPError:
                    raise ModelError("Model transport HTTPError") from None
                if self.last_attempts >= max_attempts:
                    raise failure from None
                delay = next(delays, None)
                if delay is None:
                    raise failure from None
                remaining = deadline - time.monotonic()
                if remaining <= delay:
                    raise ModelTimeoutError("Model retry exceeds remaining deadline") from None
                await asyncio.sleep(delay)
