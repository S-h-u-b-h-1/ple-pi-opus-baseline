"""Synthetic in-memory checks of Google's vendored PLE protocol bridge.

These tests do not run Docker, call a model, or measure engineering performance.
"""

import asyncio
import base64
import contextlib
import io
import json
import unittest
from unittest.mock import AsyncMock, patch

import taskbridge


def task(**updates):
    return {
        "type": "task", "protocol": 1, "session": "synthetic-test",
        "instruction": "Create a synthetic text deliverable.",
        "workdir": "/app", "limits": {"agent_timeout_sec": 120},
        "mcp_servers": [], **updates,
    }


class FakeWebSocket:
    """Queue transport implementing only the methods the bridge uses."""

    def __init__(self, first=None, responder=None):
        self.incoming = asyncio.Queue()
        self.sent = []
        self.responder = responder
        if first is not None:
            self.feed(first)

    def feed(self, value):
        self.incoming.put_nowait(value if isinstance(value, str) else json.dumps(value))

    async def recv(self):
        return await self.incoming.get()

    async def send(self, frame):
        value = json.loads(frame)
        self.sent.append(value)
        if self.responder:
            await self.responder(self, value)

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.recv()


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def run_handler(self, ws, handler):
        await asyncio.wait_for(taskbridge._session(ws, handler), timeout=2)
        # Let the bridge's finally-block cancellation settle.
        await asyncio.sleep(0)
        return [m for m in ws.sent if m["type"] in ("done", "error")]

    async def test_dispatch_write_read_exec_and_done(self):
        files = {}

        async def respond(ws, request):
            kind = request["type"]
            if kind not in ("exec", "write_file", "read_file"):
                return
            response = {"type": "result", "id": request["id"], "ok": True}
            if kind == "write_file":
                content = base64.b64decode(request["content_b64"])
                files[request["path"]] = content
                response["size"] = len(content)
            elif kind == "read_file":
                content = files[request["path"]]
                response.update(content_b64=base64.b64encode(content).decode(), size=len(content), truncated=False)
            else:
                response.update(exit_code=0, output="synthetic command output", truncated=False, timed_out=False)
            ws.feed(response)

        async def handler(session):
            self.assertEqual(session.instruction, task()["instruction"])
            self.assertEqual(session.workdir, "/app")
            self.assertEqual(await session.write_file("result.txt", "test Ω"), len("test Ω".encode()))
            self.assertEqual(await session.read_file("result.txt"), "test Ω".encode())
            result = await session.exec("printf synthetic", timeout_sec=9999)
            self.assertEqual(result["output"], "synthetic command output")
            await session.usage("synthetic-model", 11, 7, 2)
            return "Created result.txt (synthetic test)."

        ws = FakeWebSocket(task(), respond)
        terminal = await self.run_handler(ws, handler)
        self.assertEqual(terminal, [{"type": "done", "final_message": "Created result.txt (synthetic test)."}])
        self.assertEqual(next(m for m in ws.sent if m["type"] == "exec")["timeout_sec"], 600)
        self.assertEqual(next(m for m in ws.sent if m["type"] == "usage")["input_tokens"], 11)

    async def test_concurrent_requests_match_out_of_order_ids(self):
        pending = []

        async def respond(ws, request):
            if request["type"] != "exec":
                return
            pending.append(request)
            if len(pending) == 3:
                # Unknown replies must not satisfy any waiting request.
                ws.feed({"type": "result", "id": "not-issued", "output": "wrong"})
                for item in reversed(pending):
                    ws.feed({"type": "result", "id": item["id"], "exit_code": 0, "output": item["command"]})

        async def handler(session):
            results = await asyncio.gather(*(session.exec(command) for command in ("one", "two", "three")))
            self.assertEqual([r["output"] for r in results], ["one", "two", "three"])
            self.assertEqual(len({r["id"] for r in results}), 3)
            return "matched"

        terminal = await self.run_handler(FakeWebSocket(task(), respond), handler)
        self.assertEqual(terminal[-1]["final_message"], "matched")

    async def test_cancel_preserves_latest_summary(self):
        async def respond(ws, request):
            if request["type"] == "exec":
                ws.feed({"type": "cancel", "reason": "timeout"})

        async def handler(session):
            session.final_message = "Partial synthetic deliverable exists; verification incomplete."
            await session.exec("unfinished-work")

        terminal = await self.run_handler(FakeWebSocket(task(), respond), handler)
        self.assertEqual(terminal, [{"type": "done", "final_message": "Partial synthetic deliverable exists; verification incomplete."}])

    async def test_cancel_handler_can_return_final_summary(self):
        async def respond(ws, request):
            if request["type"] == "exec":
                ws.feed({"type": "cancel", "reason": "timeout"})

        async def handler(session):
            try:
                await session.exec("unfinished-work")
            except taskbridge.Cancelled:
                return "Saved synthetic result; stopped at deadline."

        terminal = await self.run_handler(FakeWebSocket(task(), respond), handler)
        self.assertEqual(terminal[-1]["final_message"], "Saved synthetic result; stopped at deadline.")

    async def test_invalid_first_frame_never_dispatches(self):
        for first in ("not json", "[]", {"type": "result"}, {"type": "task", "instruction": 7}):
            with self.subTest(first=first):
                dispatched = False

                async def handler(session):
                    nonlocal dispatched
                    dispatched = True

                terminal = await self.run_handler(FakeWebSocket(first), handler)
                self.assertFalse(dispatched)
                self.assertEqual(terminal, [{"type": "error", "message": "expected a task message first"}])

    async def test_handler_failure_has_error_terminal(self):
        async def handler(session):
            raise RuntimeError("synthetic failure")

        with contextlib.redirect_stderr(io.StringIO()):
            terminal = await self.run_handler(FakeWebSocket(task()), handler)
        self.assertEqual(terminal[-1]["type"], "error")
        self.assertIn("RuntimeError", terminal[-1]["message"])

    async def test_handler_failure_preserves_partial_deliverable_summary(self):
        async def handler(session):
            session.final_message = "Partial result, unverified."
            raise RuntimeError("synthetic failure")

        with contextlib.redirect_stderr(io.StringIO()):
            terminal = await self.run_handler(FakeWebSocket(task()), handler)
        self.assertEqual(terminal, [{"type": "done", "final_message": "Partial result, unverified."}])

    async def test_truncated_read_is_not_silently_accepted(self):
        async def respond(ws, request):
            if request["type"] == "read_file":
                ws.feed({"type": "result", "id": request["id"], "ok": True, "truncated": True,
                         "size": 20_000_000, "content_b64": "YWJj"})

        async def handler(session):
            with self.assertRaises(taskbridge.TaskError):
                await session.read_file("large.txt")
            return "rejected partial read"

        terminal = await self.run_handler(FakeWebSocket(task(), respond), handler)
        self.assertEqual(terminal[-1]["final_message"], "rejected partial read")

    async def test_chunked_write_keeps_order_and_append_flag(self):
        content = bytearray()

        async def respond(ws, request):
            if request["type"] != "write_file":
                return
            if not request["append"]:
                content.clear()
            content.extend(base64.b64decode(request["content_b64"]))
            ws.feed({"type": "result", "id": request["id"], "ok": True, "size": len(content)})

        async def handler(session):
            self.assertEqual(await session.write_file("a.txt", b"abcdefghij"), 10)
            return "saved"

        ws = FakeWebSocket(task(), respond)
        with patch.object(taskbridge, "WRITE_CHUNK", 4):
            await self.run_handler(ws, handler)
        self.assertEqual(content, b"abcdefghij")
        self.assertEqual([m["append"] for m in ws.sent if m["type"] == "write_file"], [False, True, True])

    async def test_rejected_tool_request_can_be_handled(self):
        async def respond(ws, request):
            if request["type"] == "exec":
                ws.feed({"type": "result", "id": request["id"], "ok": False, "error": "synthetic resource limit"})

        async def handler(session):
            with self.assertRaises(taskbridge.TaskError):
                await session.exec("synthetic-command")
            return "continued after rejected request"

        terminal = await self.run_handler(FakeWebSocket(task(), respond), handler)
        self.assertEqual(terminal[-1]["type"], "done")

    async def test_invalid_path_and_command_never_leave_harness(self):
        ws = FakeWebSocket()
        session = taskbridge.Session(ws, task())
        for path in ("", "x\x00y", "\ud800"):
            with self.subTest(path=repr(path)), self.assertRaises(taskbridge.TaskError):
                await session.read_file(path)
        with self.assertRaises(taskbridge.TaskError):
            await session.exec("")
        self.assertEqual(ws.sent, [])

    async def test_http_cannot_target_unadvertised_server(self):
        ws = FakeWebSocket()
        session = taskbridge.Session(ws, task(mcp_servers=[{"url": "http://127.0.0.1:8000/mcp/"}]))
        for url in ("https://example.org/", "http://127.0.0.1:8000/mcp/../secret",
                    "http://127.0.0.1:8000/mcp/%2fsecret", "http://127.0.0.1:8000/other/"):
            with self.subTest(url=url), self.assertRaises(taskbridge.TaskError):
                await session.http(url)
        self.assertEqual(ws.sent, [])

    async def test_malformed_frame_contents_are_not_logged(self):
        private = "SYNTHETIC_PRIVATE_TASK_MARKER"

        async def respond(ws, request):
            if request["type"] == "exec":
                ws.feed(private)
                ws.feed({"type": "result", "id": request["id"], "exit_code": 0, "output": "ok"})

        async def handler(session):
            await session.exec("synthetic-command")
            return "complete"

        capture = io.StringIO()
        ws = FakeWebSocket(task(), respond)
        with contextlib.redirect_stderr(capture):
            terminal = await self.run_handler(ws, handler)
        self.assertNotIn(private, capture.getvalue())
        self.assertIn("not a JSON object", capture.getvalue())
        self.assertEqual(terminal[-1]["type"], "done")

    async def test_exception_contents_are_redacted_with_and_without_summary(self):
        private = "SYNTHETIC_PRIVATE_TASK_MARKER"
        for summary in ("", "Partial result, not fully checked."):
            with self.subTest(summary=summary):
                async def handler(session):
                    session.final_message = summary
                    raise RuntimeError(private)

                capture = io.StringIO()
                ws = FakeWebSocket(task())
                with contextlib.redirect_stderr(capture):
                    terminal = await self.run_handler(ws, handler)
                self.assertNotIn(private, capture.getvalue())
                self.assertNotIn(private, json.dumps(ws.sent))
                self.assertIn("RuntimeError", capture.getvalue())
                if summary:
                    self.assertEqual(terminal[-1]["final_message"], summary)
                else:
                    self.assertEqual(terminal[-1]["type"], "error")

    async def test_reader_exception_contents_are_redacted(self):
        private = "SYNTHETIC_PRIVATE_TASK_MARKER"

        class BrokenWebSocket(FakeWebSocket):
            async def __anext__(self):
                raise RuntimeError(private)

        session = taskbridge.Session(BrokenWebSocket(), task())
        capture = io.StringIO()
        with contextlib.redirect_stderr(capture):
            await session._read()
        self.assertTrue(session.cancelled.is_set())
        self.assertNotIn(private, capture.getvalue())
        self.assertIn("RuntimeError", capture.getvalue())

    async def test_subprocess_diagnostics_log_sizes_not_private_stderr(self):
        private = "SYNTHETIC_PRIVATE_TASK_MARKER"
        stderr = asyncio.StreamReader()
        stderr.feed_data((private + "\n").encode())
        stderr.feed_eof()

        class FakeProcess:
            returncode = 0
            async def wait(self):
                return 0

        process = FakeProcess()
        process.stderr = stderr
        ws = FakeWebSocket()
        session = taskbridge.Session(ws, task())
        capture = io.StringIO()
        with patch.object(taskbridge.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)), \
             patch.object(taskbridge, "_stop", AsyncMock()), \
             contextlib.redirect_stderr(capture):
            result = await taskbridge.run_process(["synthetic"], session)
        self.assertNotIn(private, capture.getvalue())
        self.assertNotIn(private, json.dumps(ws.sent))
        self.assertIn("bytes", capture.getvalue())
        # Raw stderr remains available in memory to the immediate caller.
        self.assertEqual(result.stderr, private)


if __name__ == "__main__":
    unittest.main()
