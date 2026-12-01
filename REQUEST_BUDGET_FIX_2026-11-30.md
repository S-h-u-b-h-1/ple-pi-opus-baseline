# AXIS request-budget fix — 30 November 2026

This update is based on the latest recovered checkpoint commit
`c744fb4c0750c7c26a40bab8ab68e4fd29967b53`. It preserves its malformed-fence
repair, three regression tests, real loopback protocol tests, dataset-access
notes and local pilot setup. No task score or new submission is claimed.

## Reproduced issues fixed

- A phase could use its final model request for a tool and then return no plan,
  worker summary or verifier verdict. The final request now disables tools and
  requests the required answer. Retry allowances preserve that final request.
- The verifier could consume all but one request, leaving an unusable repair
  budget. Reviews now preserve repair and fresh-review requests when enough
  remain. Repairs reserve two requests for independent inspection and verdict.

Three focused tests fail against `c744fb4` and pass with the patch: a busy planner
must return its ledger; a long repair must retain a fresh inspection and verdict;
and a busy first reviewer must leave enough budget for repair and re-review.
The pre-existing malformed-fence fix and tests are unchanged.

## Measured validation

In the current cloud runner (Python 3.12.14), the combined suite passes **84/84**,
with **0 failures and 0 skips**. This includes the two pre-existing real localhost
WebSocket protocol tests, now able to run on this runner. Their emitted frames
also pass the bundled official protocol validator. This does not establish Docker
compatibility, model behavior or engineering task accuracy. The earlier Mac
runner's two socket-permission skips remain historical observations, not passes.

Command: `PYTHONPATH=../official-kit-snapshot python3 -m unittest discover -s tests -v`.
Python compilation and `git diff --check` also pass. The official kit snapshot is
`5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`; configuration validation passes.
The official check is blocked by missing `MODEL_PROXY_URL`/`MODEL_PROXY_KEY`;
Docker is absent on this cloud runner. The artifact review still finds **0/29**
usable tasks. No remote model calls or engineering-task evaluations were made.

Request allocation remains a design choice pending real-task measurement. A
provider that ignores `tool_choice=none`, a deadline, a token limit or a transport
failure can still leave a phase unverified. The harness does not convert an
incomplete review into a claimed pass.

## Preserved next steps

The separate `runtime-setup/` directory is preserved byte-for-byte from the latest
checkpoint. Dataset browser access was previously granted; terminal credentials
and a capable authorized runner are still required. Follow the existing pilot
and evaluation plans, keep the true model/kit/dataset provenance, and generate
artifacts only through the official runner. No paid calls, device changes, public
repository publication or Kaggle writeup submission were performed in this update.
