# Managed Agent Config

> **When to Read This:** Load this document when you are changing the agent's prompt, voice, model selection, session options, or changing the Soniox Omnio MLLM wiring on the Python side.

## Where It Lives

All managed agent configuration is in `server/src/agent.py`. The browser sends `{ channelName, rtcUid, userUid }` to `POST /startAgent`, which the FastAPI handler forwards to `agent.start(...)`. That method builds an SDK-driven agent and creates an async session.

## The Agent Builder Chain

`AsyncAgora` is constructed once at `Agent.__init__` time and held as `self.client`. Soniox Omnio is a speech-to-speech MLLM, so there are no STT/LLM/TTS stages. The prompt, greeting, voice and model live on the `SonioxOmnio` vendor (it sends `vendor: soniox` and defaults the Soniox Omnio URL; Omnio decides end of turn itself and transcribes the caller itself, so no `turn_detection` or `input_audio_transcription` is sent); `advanced_features` and `parameters` live on `AgoraAgent`. The SDK routes every `vendor: soniox` MLLM through Agora's preview endpoint with `agora-feature: avatar-actions`; the model and URL play no part.

```python
from agora_agent import Area, AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent.agentkit.vendors import SonioxOmnio

# --- at __init__ time (SONIOX_API_KEY required) ---
self.client = AsyncAgora(area=Area.US, app_id=self.app_id, app_certificate=self.app_certificate)

# --- at start() time ---
# SONIOX_MODEL is passed only when set; otherwise the SDK default (omnio-v1) applies.
mllm_options = {"model": self.soniox_model} if self.soniox_model else {}
mllm = SonioxOmnio(
    api_key=self.soniox_api_key,
    voice=self.soniox_voice,
    instructions=EMMA_PROMPT,
    greeting_message=self.greeting,
    **mllm_options,
)
agora_agent = AgoraAgent(
    client=self.client,
    advanced_features={"enable_rtm": True},
    parameters={"data_channel": "rtm", "enable_error_message": True, "enable_metrics": True},
).with_mllm(mllm)

session = agora_agent.create_async_session(
    channel=channel_name,
    agent_uid=str(agent_uid),
    remote_uids=[str(user_uid)],
    enable_string_uid=False,
    idle_timeout=30,
    expires_in=3600,
)
agent_id = await session.start()
return {"agent_id": agent_id, "channel_name": channel_name, "status": "started"}
```

The exact field names track the SDK release that adds `SonioxOmnio`; re-verify them if you change the SDK version.

## Editing Each Surface

### Change the prompt

Edit the `EMMA_PROMPT` string constant at the top of `agent.py`. Keep it concise — long prompts amplify LLM latency.

### Change the greeting

Change `DEFAULT_GREETING` in `server/src/agent.py`.

### Change the voice or model

Set `SONIOX_VOICE` (default `Emma`) and `SONIOX_MODEL` (unset uses the SDK default `omnio-v1`) in `server/.env`. The URL is the `SonioxOmnio` default (SDK constant `SONIOX_OMNIO_URL`); the SDK routes every `vendor: soniox` MLLM through Agora's preview endpoint with `agora-feature: avatar-actions`, whatever the model or URL. Omnio answers in the caller's language; pass `single_language=True` / `initial_language="en"` to `SonioxOmnio(...)` to pin one language. Other Soniox session fields (for example `timezone`, `recognition_context`, `max_duration_ms` or `voice_isolation_enabled`) can be passed through `params={...}` on `SonioxOmnio(...)`; see the [Soniox Omnio configuration docs](https://docs.soniox.com/omnio/configuration).

### Session-Level Tuning

- `idle_timeout` (seconds) — drop to 15 for short demos.
- `expires_in` (seconds) — keep aligned with `token_expire` in `get_config`.
- `agent_uid` — the UID the agent occupies in the channel; must match the value the browser expects.
- `enable_string_uid` — `False` keeps UIDs numeric for both RTC and RTM. Flipping to `True` requires matching changes in the browser join path.

`data_channel`, `enable_error_message`, and `enable_metrics` are session-level parameters but live in the `parameters=` dict on `AgoraAgent`, not in `create_async_session`.

## Async Lifetime

`Agent` is constructed once at module import (`agent = Agent()` in `server.py`). Every request reuses the same instance. `Agent.start` returns the new session metadata; `Agent.stop(agent_id)` ends the corresponding session.

Do not hold per-request state on `Agent`. If you need correlation, use the returned `agent_id` and pass it through subsequent calls.

## Response Contract

`startAgent` returns:

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "agent_id": "string",
    "channel_name": "string",
    "status": "started"
  }
}
```

The client stores `agent_id` in `agoraData` and later passes it to `/api/stopAgent`.

Stop is idempotent: `Agent.stop` tries `session.stop()` on the in-memory session first, and falls back to stop-by-ID through `create_preview_session_clients(client, [PreviewFeatures.SONIOX_OMNIO])` with a ConvoAI token header if the session is stale or unknown (`client.stop_agent` only reaches production and cannot stop preview agents). Both paths succeed without error.

## Verification

`bun run verify:backend` runs `py_compile` so syntax errors surface, but it does not exercise behavior. `bun run verify:local:fastapi` runs the FastAPI app with `FakeAgent` patched in to ensure routes match expected shapes without touching the real Agora cloud.

After editing `agent.py`, run:

```bash
bun run verify:backend
bun run verify:local:fastapi
bun run verify:web:api
```

## Failure Modes

| Symptom                                                | Cause                                                                  |
| ------------------------------------------------------ | ---------------------------------------------------------------------- |
| Routes return `500 Service not properly configured`    | Missing `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, or `SONIOX_API_KEY`; `Agent()` raises `ValueError` at import and `agent` stays `None`. |
| `400` from `/startAgent` on a valid request            | `Agent.start` raised `ValueError` — usually missing UID fields.         |
| Agent joins but never speaks                           | Wrong `SONIOX_API_KEY`, or an unknown `SONIOX_VOICE`.                             |
| Agent state stuck in `IDLE`                            | `enable_rtm` missing from `advanced_features` or RTM not subscribed yet. |
| Transcript fragments arrive but no metrics             | `parameters.enable_metrics` not set.                                     |
| Import error on `from agora_agent.agentkit import ...` | SDK install mismatch; re-run `pip install -r server/requirements.txt` (installs the published SDK).          |

## See Also

- [Back to Architecture](../02_architecture.md)
- [Back to Workflows](../05_workflows.md)
- [Session Lifecycle](session_lifecycle.md)
