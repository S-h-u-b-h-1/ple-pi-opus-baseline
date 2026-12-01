"""Real loopback WebSocket transport; synthetic evaluator, no model or Docker.

If the official PLE kit is importable as ``kit.protocol``, every emitted frame
also passes its parser and request/usage validators. Put the kit root on
PYTHONPATH to enable that additional check; it is not a runtime dependency.
"""

import asyncio
import base64
import json
import unittest

from websockets.asyncio.client import connect

import taskbridge

try:
    from kit import protocol as official_protocol
except ModuleNotFoundError as exc:
    if exc.name not in {"kit", "kit.protocol"}:
        raise
    official_protocol = None


class LoopbackProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def exchange(self, handler, respond):
        """Run one real handshake through close, bounded to five seconds."""
        frames = []

        async def on_connect(ws):
            await taskbridge._session(ws, handler)

        async with asyncio.timeout(5):
            try:
                server = await taskbridge._ws_serve(
                    on_connect, "127.0.0.1", 0,
                    max_size=taskbridge.MAX_FRAME, ping_interval=None,
                    close_timeout=1,
                )
            except PermissionError as exc:
                self.skipTest(f"Loopback socket unavailable: {type(exc).__name__}")
            async with server:
                port = server.sockets[0].getsockname()[1]
                async with connect(
                    f"ws://127.0.0.1:{port}", proxy=None,
                    max_size=taskbridge.MAX_FRAME, ping_interval=None,
                    open_timeout=2, close_timeout=1,
                ) as ws:
                    await ws.send(json.dumps({
                        "type": "task", "protocol": 1,
                        "session": "synthetic-loopback",
                        "instruction": "Create and inspect a synthetic file.",
                        "workdir": "/app",
                        "limits": {"agent_timeout_sec": 60,
                                   "exec_timeout_sec": 600,
                                   "max_output_bytes": 100000,
                                   "max_write_bytes": 10000000},
                        "mcp_servers": [],
                    }))
                    # Read until the actual server closes, so a duplicate
                    # terminal frame cannot hide behind the first one.
                    async for raw in ws:
                        self.assertIsInstance(raw, str)
                        frame = json.loads(raw)
                        if official_protocol is not None:
                            self.assertEqual(official_protocol.parse_frame(raw), frame)
                            if frame["type"] in official_protocol.REQUESTS:
                                official_protocol.check_request(frame)
                            elif frame["type"] == "usage":
                                official_protocol.check_usage(frame)
                        frames.append(frame)
                        reply = respond(frame)
                        if reply is not None:
                            await ws.send(json.dumps(reply))
        terminal = [f for f in frames if f["type"] in {"done", "error"}]
        self.assertEqual(len(terminal), 1, frames)
        return frames, terminal[0]

    async def test_real_handshake_file_exec_usage_and_one_done(self):
        files = {}
        content = "Synthetic loopback result: Ω\n".encode()

        def respond(frame):
            kind = frame["type"]
            if kind in {"usage", "done", "error", "log"}:
                return None
            reply = {"type": "result", "id": frame["id"], "ok": True}
            if kind == "write_file":
                self.assertFalse(frame["append"])
                files[frame["path"]] = base64.b64decode(frame["content_b64"], validate=True)
                reply["size"] = len(files[frame["path"]])
            elif kind == "read_file":
                data = files[frame["path"]]
                reply.update(content_b64=base64.b64encode(data).decode(),
                             size=len(data), truncated=False)
            elif kind == "exec":
                self.assertEqual(frame["command"], "printf synthetic")
                self.assertEqual(frame["timeout_sec"], 2)
                reply.update(exit_code=0, output="synthetic", truncated=False, timed_out=False)
            else:
                self.fail(f"Unexpected request: {kind}")
            return reply

        async def handler(session):
            self.assertEqual(session.workdir, "/app")
            self.assertEqual(await session.write_file("result.txt", content), len(content))
            self.assertEqual(await session.read_file("result.txt"), content)
            result = await session.exec("printf synthetic", timeout_sec=2)
            self.assertEqual(result["output"], "synthetic")
            await session.usage("synthetic-model", 10, 3, 0)
            return "Created and read result.txt; synthetic command completed."

        frames, terminal = await self.exchange(handler, respond)
        self.assertEqual(files, {"result.txt": content})
        self.assertEqual([f["type"] for f in frames],
                         ["write_file", "read_file", "exec", "usage", "done"])
        ids = [f["id"] for f in frames if "id" in f]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(terminal, {"type": "done", "final_message":
                         "Created and read result.txt; synthetic command completed."})

    async def test_real_cancel_releases_request_and_preserves_summary_once(self):
        summary = "Partial synthetic file exists; final inspection incomplete."

        def respond(frame):
            if frame["type"] == "exec":
                return {"type": "cancel", "reason": "timeout"}
            return None

        async def handler(session):
            session.final_message = summary
            await session.exec("synthetic pending command")
            self.fail("A cancelled request unexpectedly resumed normally")

        frames, terminal = await self.exchange(handler, respond)
        self.assertEqual([f["type"] for f in frames], ["exec", "done"])
        self.assertEqual(terminal, {"type": "done", "final_message": summary})


if __name__ == "__main__":
    unittest.main()
