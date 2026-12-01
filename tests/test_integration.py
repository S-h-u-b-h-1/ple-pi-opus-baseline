"""Synthetic integration only: no PLE tasks, remote models, or network sockets."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest

import httpx

from engineering_tools import ToolRouter
from harness import Config, solve
from model_client import ChatClient


class SyntheticSession:
    def __init__(self, folder, target):
        self.workdir = str(folder)
        self.instruction = 'Write a JSON file at ' + str(target) + ' with synthetic calculated value 42.'
        self.mcp_servers = []
        self.final_message = ''
        self.logs, self.usages = [], []

    def time_left(self):
        return 3000

    async def log(self, text):
        self.logs.append(text)

    async def usage(self, *args):
        self.usages.append(args)

    async def write_file(self, path, content):
        raw = content.encode() if isinstance(content, str) else content
        Path(path).write_bytes(raw)
        return len(raw)

    async def read_file(self, path):
        return Path(path).read_bytes()

    async def exec(self, command, timeout_sec=120):
        # Only our static artifact-inspection script is used in this test.
        process = await asyncio.create_subprocess_shell(command, cwd=self.workdir,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout_sec)
        return {'exit_code': process.returncode, 'output': stdout.decode() + stderr.decode(),
                'truncated': False, 'timed_out': False}


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_router_transport_and_harness_create_and_check_synthetic_artifact(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'answer.json'
            ledger = {'requirements': [{'id': 'R1', 'path': str(target), 'format': 'json',
                'criteria': ['contains value 42'], 'sources': ['synthetic task instruction'],
                'mandatory': True}], 'method': 'Write JSON, reopen and validate.'}
            def text_message(value):
                return {'role': 'assistant', 'content': value}
            def tool_message(name, args, callid):
                return {'role': 'assistant', 'content': None, 'tool_calls': [{
                    'id': callid, 'type': 'function', 'function': {
                        'name': name, 'arguments': json.dumps(args)}}]}
            messages = [
                text_message(json.dumps(ledger)),
                tool_message('write_file', {'path': str(target), 'content': '{"value": 42}'}, 'write1'),
                text_message('Delivered the requested synthetic JSON file.'),
                tool_message('read_file', {'path': str(target)}, 'read1'),
                text_message(json.dumps({'status': 'pass', 'checked_requirements': ['R1'], 'findings': []})),
            ]
            captured = []
            def provider(request):
                captured.append(json.loads(request.content))
                message = messages.pop(0)
                return httpx.Response(200, json={'choices': [{'message': message,
                    'finish_reason': 'tool_calls' if message.get('tool_calls') else 'stop'}],
                    'usage': {'prompt_tokens': 500, 'completion_tokens': 100}})
            session = SyntheticSession(folder, target)
            client = ChatClient('https://synthetic.invalid/v1', 'synthetic-key', 'synthetic-model',
                                transport=httpx.MockTransport(provider))
            result = await solve(session, client=client, router=ToolRouter(session),
                                 config=Config(max_calls=15))
            self.assertEqual(json.loads(target.read_text()), {'value': 42})
            self.assertIn('Independent review: pass', result)
            self.assertEqual(len(captured), 5)
            self.assertEqual(client.request_count, 5)
            self.assertEqual(len(session.usages), 5)
            self.assertFalse(messages)
            self.assertNotIn(str(target), '\n'.join(session.logs))
            self.assertNotIn('synthetic-key', '\n'.join(session.logs))
            self.assertEqual(captured[-1]['messages'][-1]['role'], 'tool')


if __name__ == '__main__':
    unittest.main()
