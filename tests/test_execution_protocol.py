"""In-memory PLE protocol smoke for script execution; no model or benchmark run."""

import asyncio
import base64
import json
from pathlib import Path
import tempfile
import unittest

from engineering_tools import ToolRouter
import taskbridge

try:
    from kit import protocol as official_protocol
except ModuleNotFoundError as exc:
    if exc.name not in {"kit", "kit.protocol"}:
        raise
    official_protocol = None


class MemorySocket:
    def __init__(self, task):
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()
        self.incoming.put_nowait(json.dumps(task))

    async def recv(self):
        return await self.incoming.get()

    async def send(self, frame):
        await self.outgoing.put(frame)

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.recv()


class ExecutionProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def protocol_run(self, folder, script, outputs):
        task = {"type": "task", "protocol": 1, "session": "in-memory-smoke",
                "instruction": "Run a synthetic generator and inspect its outputs.",
                "workdir": str(folder), "limits": {"agent_timeout_sec": 20,
                "exec_timeout_sec": 120, "max_output_bytes": 100000,
                "max_write_bytes": 10000000}, "mcp_servers": []}
        ws = MemorySocket(task)
        observed = {}

        async def handler(session):
            router = ToolRouter(session)
            await session.write_file("generator.py", script)
            result = await router.execute("run_script", {
                "path": "generator.py", "expected_outputs": outputs}, "worker")
            observed.update(json.loads(result))
            return "Synthetic generator status: " + str(observed["ok"])

        work = asyncio.create_task(taskbridge._session(ws, handler))
        frames = []
        async with asyncio.timeout(15):
            while True:
                raw = await ws.outgoing.get()
                frame = json.loads(raw)
                if official_protocol is not None:
                    self.assertEqual(official_protocol.parse_frame(raw), frame)
                    if frame["type"] in official_protocol.REQUESTS:
                        official_protocol.check_request(frame)
                frames.append(frame)
                kind = frame["type"]
                if kind in {"done", "error"}:
                    break
                if kind == "log" or kind == "usage":
                    continue
                reply = {"type": "result", "id": frame["id"], "ok": True}
                if kind == "write_file":
                    destination = folder / frame["path"]
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    mode = "ab" if frame["append"] else "wb"
                    with destination.open(mode) as handle:
                        handle.write(base64.b64decode(frame["content_b64"], validate=True))
                    reply["size"] = destination.stat().st_size
                elif kind == "exec":
                    process = await asyncio.create_subprocess_shell(
                        frame["command"], cwd=folder,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT)
                    output, _ = await process.communicate()
                    reply.update(exit_code=process.returncode, output=output.decode(),
                                 truncated=False, timed_out=False)
                else:
                    self.fail("unexpected protocol request: " + kind)
                await ws.incoming.put(json.dumps(reply))
            await work
        self.assertEqual(frames[-1]["type"], "done", frames)
        return observed, frames

    async def test_generator_execution_and_partial_failure_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            target = folder / "submission" / "answer.json"
            target.parent.mkdir()
            target.write_text('{"value": 0}')
            success, success_frames = await self.protocol_run(folder,
                "from pathlib import Path\n"
                "Path('submission/answer.json').write_text('{\"value\": 42}')\n",
                ["submission/answer.json"])
            self.assertTrue(success["ok"])
            self.assertTrue(success["artifacts"][0]["changed"])
            self.assertEqual(json.loads(target.read_text()), {"value": 42})
            self.assertEqual(success["exit_code"], 0)
            self.assertEqual(sum(frame["type"] == "exec" for frame in success_frames), 4)

            unchanged, _ = await self.protocol_run(folder,
                "from pathlib import Path\n"
                "Path('submission/answer.json').write_text('{\"value\": 42}')\n",
                ["submission/answer.json"])
            self.assertFalse(unchanged["ok"])
            self.assertEqual(unchanged["exit_code"], 0)
            self.assertFalse(unchanged["artifacts"][0]["changed"])

            partial, _ = await self.protocol_run(folder,
                "from pathlib import Path\n"
                "Path('submission/answer.json').write_text('{\"value\": 43}')\n"
                "raise RuntimeError('synthetic interrupted build')\n",
                ["submission/answer.json", "submission/second.json"])
            self.assertFalse(partial["ok"])
            self.assertEqual(partial["exit_code"], 1)
            self.assertEqual(json.loads(target.read_text()), {"value": 43})
            self.assertEqual([a["exists"] for a in partial["artifacts"]], [True, False])
            self.assertTrue(partial["artifacts"][0]["changed"])


if __name__ == "__main__":
    unittest.main()
