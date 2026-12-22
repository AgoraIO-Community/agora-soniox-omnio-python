# Test results

Status: automated live smoke test and manual browser test passed on 2026-12-15 against the released SDK.

- Recipe: `agora-soniox-omnio-python`
- SDK: `agora-agents` 2.18.0 from the registry (PyPI wheel, installed into a fresh `server/venv` by `bun run setup`)

## Automated checks

Run on 2026-12-15 after recreating `server/venv` from scratch:

| Command | Result |
| --- | --- |
| `pip show agora-agents` | 2.18.0, regular install in `server/venv` site-packages |
| `cd server && venv/bin/python -m pytest -q tests` | pass (18 tests) |
| `cd web && bun run lint` | pass |
| `bun run verify:local` (backend compile, local FastAPI and proxy checks, build) | pass |
| `bun run verify` (doctor, API contracts, build) | pass |

## Agora CLI setup

Not run in this pass.

## Manual browser test

Manual browser test by the maintainer on 2026-12-15 with a real microphone: **pass**.

## Known limitation: latency metrics

Agora's Soniox integration does not publish latency metrics (RTM `message.metrics`) yet, so the latency panel stays empty. This is expected and not a demo bug.

## Live session

Automated end-to-end smoke test on 2026-12-15: **pass**.

- SDK tested: `agora-agents` 2.18.0 from PyPI.
- Setup: the server was started locally and driven through its HTTP API. A headless RTC test client played a recorded question in place of a microphone. `SONIOX_MODEL` was unset, so the SDK default model applied.
- The agent started through the `/startAgent` endpoint (HTTP 200) and reached `RUNNING` on the preview endpoint.
- Audio: 41 audible greeting frames and 195 audible reply frames.
- History contained the greeting "Hi, I'm Emma. How can I help?", the caller's question, and an assistant reply.
- Routing: the `/join` request went to the preview host with `agora-feature: avatar-actions`, `vendor: soniox`, the Soniox Omnio URL, model `omnio-v1` (SDK default), and voice `Emma`. It had no `turn_detection`, no `input_audio_transcription`, and no `mllm.enable` (15/15 body checks). Stop went to the preview host with `agora-feature: avatar-actions`.
- Stop through the `/stopAgent` endpoint returned HTTP 200, and the agent reached `STOPPED`.
- Not covered by the automated run: the browser UI, a real microphone, RTM transcripts in the browser, and mute during an utterance (the manual browser test covered the UI and microphone path).

## 2026-12-22: SDK v3

The backend moved to `agora-agents==3.0.0b1` (ephemeral sessions, `agora-feature: avatar-actions` added by the SDK). `server/tests/test_agent.py` now asserts the exact v3 requests through an httpx mock transport; the backend tests pass on Python 3.10 and 3.13. The entries above record the SDK v2 version, which the `v2` branch keeps.
