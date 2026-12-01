"""Local AXIS pilot only: bound harness work, not the official task/grader."""
import asyncio
from dataclasses import replace

import taskbridge
from harness import Config, solve
from model_client import ChatClient


async def solve_pilot(session):
    config = replace(Config.from_env(), max_wall_seconds=1450.0, context_chars=24000,
                     execution_guard=True)
    # Inside the harness process: cooperative cancellation at 25 minutes.
    # Official task timeouts, containers and graders are untouched.
    client = ChatClient.from_env(api_compatibility="ollama")
    await asyncio.wait_for(solve(session, client=client, config=config), timeout=1500.0)


if __name__ == "__main__":
    taskbridge.run(solve_pilot)
