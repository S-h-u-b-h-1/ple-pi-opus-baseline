#!/usr/bin/env python3
"""Run the local pilot with temporary Ollama/Caddy services when absent."""
import argparse
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

from run_study import MODELS, SOURCE

OLLAMA = "http://127.0.0.1:11434/v1/models"
GATE = "http://127.0.0.1:8090/v1/models"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def probe(url, key=None):
    headers = {"Authorization": "Bearer " + key} if key else {}
    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=3) as response:
            return response.status, json.loads(response.read(1024 * 1024))
    except urllib.error.HTTPError as error:
        return error.code, {}
    except urllib.error.URLError as error:
        if getattr(error.reason, "errno", None) == errno.ECONNREFUSED:
            return None, {}
        raise RuntimeError("Local service access failed; no alternate route or permission change attempted") from None


@contextmanager
def service(url, expected_status, argv, env, log):
    status, _ = probe(url)
    if status == expected_status:
        print(f"Reusing {argv[0]}", flush=True)
        yield
        return
    if status is not None:
        raise RuntimeError(f"Unexpected service on {url}: HTTP {status}; left unchanged")
    print(f"Starting temporary {argv[0]}; log: {log}", flush=True)
    with log.open("x") as stream:
        process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                                   stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 60
            while True:
                if process.poll() is not None:
                    raise RuntimeError(f"{argv[0]} stopped during startup; inspect {log}")
                status, _ = probe(url)
                if status == expected_status:
                    break
                if status is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"{argv[0]} did not become ready; inspect {log}")
                time.sleep(1)
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def read_key(path):
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise RuntimeError("The existing local.env must have mode 600")
    lines = path.read_text().splitlines()
    if len(lines) != 1 or not lines[0].startswith("MODEL_API_KEY="):
        raise RuntimeError("The existing local.env must contain only MODEL_API_KEY")
    key = lines[0].split("=", 1)[1]
    if len(key) != 48 or any(c not in "0123456789abcdef" for c in key):
        raise RuntimeError("Expected the existing 24-byte hexadecimal local gate key")
    return key


def verify_gate(key):
    if probe(GATE)[0] != 401 or probe(GATE, "invalid-pilot-key")[0] != 401:
        raise RuntimeError("The local gate must reject missing and incorrect credentials")
    status, payload = probe(GATE, key)
    available = {item.get("id") for item in payload.get("data", []) if isinstance(item, dict)}
    if status != 200 or not set(MODELS) <= available:
        raise RuntimeError("The authenticated gate must list both cached study models")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    credential, work = args.env_file.resolve(), args.work.resolve()
    if SOURCE in credential.parents or SOURCE == work or SOURCE in work.parents or work.exists():
        parser.error("Use an existing credential outside the source and a new study directory outside it")
    key = read_key(credential)
    config = credential.parent.parent / "Caddyfile"
    if not config.is_file():
        parser.error("The existing Caddyfile is missing beside the private credential directory")
    logs = work.with_name(work.name + "-services")
    logs.mkdir(mode=0o700, parents=True)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "TMPDIR", "LANG") if k in os.environ}
    ollama_env = {**env, "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_CONTEXT_LENGTH": "16384",
                  "OLLAMA_NUM_PARALLEL": "1"}
    caddy_env = {**env, "MODEL_SERVER": "127.0.0.1:11434", "MODEL_API_KEY": key,
                 "GATE_ADDRESS": ":8090"}
    with service(OLLAMA, 200, ["ollama", "serve"], ollama_env, logs / "ollama.log"):
        with service(GATE, 401, ["caddy", "run", "--config", str(config)], caddy_env, logs / "caddy.log"):
            verify_gate(key)
            print("Local services ready; starting four paired pilot runs.", flush=True)
            result = subprocess.run([sys.executable, str(SOURCE / "run_study.py"),
                "--kit", str(args.kit.resolve()), "--work", str(work),
                "--env-file", str(credential), "--run"], check=False)
            return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"STOP: {error}", file=sys.stderr)
        sys.exit(1)
