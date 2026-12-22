# agora-soniox-omnio-python

A voice agent on Soniox Omnio, a speech-to-speech model. A Next.js voice client talks to a FastAPI backend that starts the agent with the Agora Python Agent SDK (`SonioxOmnio`). You talk, the agent hears your audio and answers in the Soniox voice you pick (Emma by default), and the UI shows live transcripts, agent state and latency metrics. Latency metrics are not yet available for Soniox Omnio sessions, so the latency panel stays empty.

This version uses the Agora Agents Python SDK v3 (`agora-agents==3.0.0b1`, pinned exactly in `server/requirements.txt`, so pip installs the pre-release). Soniox Omnio is an early access (EAP) provider: each start is an ephemeral session, and the SDK adds the `agora-feature: avatar-actions` header to every session whose `mllm.vendor` is `soniox`, so there is nothing extra to configure. Your Agora project must be entitled to the early access feature. The [`v2`](https://github.com/AgoraIO-Community/agora-soniox-omnio-python/tree/v2) branch keeps the SDK v2 version (`agora-agents>=2.18.0,<3.0.0`).

## Requirements

- Python 3.10+, [Bun](https://bun.sh), and Node.js 22+
- The [Agora CLI](https://github.com/AgoraIO/cli)
- An Agora project with an App ID and App Certificate ([Agora Console](https://console.agora.io)), with Conversational AI enabled and entitled to the Soniox Omnio early access feature
- A Soniox API key ([soniox.com](https://soniox.com))

## Quick start

Install the CLI and sign in (skip if `agora` is already on your PATH):

```bash
curl -fsSL https://raw.githubusercontent.com/AgoraIO/cli/main/install.sh | sh -s -- --add-to-path
agora login
```

Create the project. This clones the repo and writes `server/.env` with your Agora App ID and certificate:

```bash
agora init my-soniox-agent --recipe agora-soniox-omnio-python
cd my-soniox-agent
```

Add your Soniox API key to `server/.env`:

```bash
SONIOX_API_KEY=your_soniox_api_key
```

Install and run:

```bash
bun run setup
bun run dev            # FastAPI on :8000, Next.js on :3000
```

Open [http://localhost:3000](http://localhost:3000) and click **Start conversation**.

### Manual setup

1. `git clone https://github.com/AgoraIO-Community/agora-soniox-omnio-python` and `cd agora-soniox-omnio-python`
2. `cp server/.env.example server/.env`
3. `agora project env write server/.env` (run `agora project use <project>` first, or pass `--project <name-or-id>`), or `agora quickstart env write .`
4. Fill in `SONIOX_API_KEY` in `server/.env`.

Run `cp` first: `agora project env write` on a clone without an env file writes only the two Agora keys and no Soniox lines.

Then run `bun run setup` and `bun run dev`.

## Environment variables

The backend reads `server/.env` (loaded in `server/src/server.py`).

| Variable | Required | Default | Description |
| --- | :---: | :---: | --- |
| `AGORA_APP_ID` | yes | | Agora App ID |
| `AGORA_APP_CERTIFICATE` | yes | | Agora App Certificate. Server only. |
| `SONIOX_API_KEY` | yes | | Soniox API key. Server only. |
| `SONIOX_VOICE` | no | `Emma` | Soniox Omnio voice. |
| `SONIOX_MODEL` | no | `omnio-v1` (SDK default) | Soniox Omnio model. Leave unset to use the SDK default. |
| `PORT` | no | `8000` | FastAPI port. |
| `AGENT_BACKEND_URL` | deploy only | | URL the Next.js app rewrites `/api/*` to. The dev scripts set it for you. |

## How it works

1. The browser calls `/api/get_config`. FastAPI returns the App ID, one RTC+RTM token for a concrete user UID, a channel name and the agent UID.
2. The browser joins the RTC channel, logs in to RTM and publishes the microphone.
3. The browser calls `/api/startAgent`. FastAPI builds the agent (prompt and greeting on the agent, `SonioxOmnio` as its realtime model) and starts it as an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`). The response's `agent_id` is the session ID.
4. Transcripts and agent state arrive in the browser over RTM. Your transcript appears once per completed turn; the agent's transcript streams per sentence.
5. On hang-up the browser calls `/api/stopAgent` with the agent ID. Stopping a session that has already ended succeeds.

## Language

Omnio answers in the language the caller speaks. To pin the call to one language, pass `single_language=True` and `initial_language="en"` (any language code) to `SonioxOmnio(...)` in `server/src/agent.py`. `language_hints=["en", "es"]` tells Omnio which languages to expect.

Other Soniox session fields (for example `timezone`, `recognition_context`, `max_duration_ms` or `voice_isolation_enabled`) can be passed through `params={...}` on `SonioxOmnio(...)`; see the [Soniox Omnio configuration docs](https://docs.soniox.com/omnio/configuration).

## Muting and turn detection

Omnio decides on its own when you are done speaking, and it does that when it hears silence. Muting therefore sends about 1.5 s of silence before it releases the microphone: if the track were stopped instantly, the turn would stay open and the agent would never answer when you mute mid-sentence. The delay is `MUTE_RELEASE_DELAY_MS` in [`web/src/components/ConversationComponent.tsx`](./web/src/components/ConversationComponent.tsx). There is no turn detection setting to configure; the SDK sends none.

## Verify

```bash
(cd server && venv/bin/python -m pytest -q tests)
bun run verify:backend
bun run verify:web
bun run verify:local:fastapi
bun run verify:web:proxy
```

These run without cloud credentials. The backend tests drive the real SDK through an httpx mock transport and assert the exact v3 requests; `(cd server && venv/bin/python -m pytest -k dry_run -s tests)` prints the resolved start request body. For a real session, start the app with valid credentials and confirm the agent greets you and transcripts appear. If the agent does not join, run `agora project doctor --deep`. A 400 or 403 from the start request usually means the project is not entitled to the Soniox Omnio early access feature.

## Deploy

Deploy `web/` as a Next.js app and `server/` as a reachable Python service. Set `AGENT_BACKEND_URL` in the web deployment to the public FastAPI URL, and keep `AGORA_APP_CERTIFICATE` and `SONIOX_API_KEY` on the server.

See [ARCHITECTURE.md](./ARCHITECTURE.md), [AGENTS.md](./AGENTS.md), and the [recipe guide](./docs/ai/RECIPE.md) for the request flow and extension points. Licensed under [MIT](./LICENSE).
