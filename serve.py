# Copyright 2026 Shubhaang Kataruka
# SPDX-License-Identifier: Apache-2.0
"""Official PLE WebSocket entry point, binding to 0.0.0.0:$PORT."""
import taskbridge
from harness import solve

if __name__ == "__main__":
    taskbridge.run(solve)
