# EvatarFramework

EvatarFramework is a LiveKit-native framework for real-time voice interaction.
It owns stable audio/event contracts, remote ASR/LLM/TTS provider integration,
LiveKit `AgentSession` composition, and a localhost operations console. Model
processes, downloads, accelerators, and deployment lifecycles belong to external
providers.

## Architecture

```text
React operations console -> localhost FastAPI -> encrypted provider database
                                              -> external ASR / LLM / TTS URLs

browser/native audio -> LiveKit -> AgentSession -> selected remote providers
```

`AgentSession` is the sole owner of turn detection, history, model orchestration,
playback, interruption, and idle behavior. The framework does not run a second
conversation state machine and does not start Paraformer, CosyVoice, Ollama,
vLLM, or any other model server.

Supported provider protocols are:

- ASR model test: OpenAI-compatible `/v1/audio/transcriptions`.
- Realtime ASR: the legacy EvatarFramework WebSocket protocol v1 or the official FunASR
  WebSocket protocol through the optional external plugin package.
- LLM: OpenAI-compatible Chat Completions, including streaming.
- TTS: OpenAI-compatible `/v1/audio/speech` or official CosyVoice2 `/inference_*` endpoints through
  the optional external plugin package.

## Install

Python 3.11 or newer is required.

```powershell
python -m pip install -e ".[dev,runtime]"
```

Install the separately versioned remote voice adapters only when selecting FunASR or CosyVoice2:

```powershell
python -m pip install -e D:\Project\MyProject\EvatarFramework-plugins
```

Core/runtime installation does not install model runtimes, PyTorch, CUDA,
CosyVoice, sherpa-onnx, or model download tooling. The optional `identity` extra
is separate because it includes SpeechBrain and FAISS.

## Run

External ASR, LLM, and TTS endpoints must already be running. Start the framework
in three terminals:

```powershell
# Terminal 1: LiveKit
docker compose -f deploy/livekit/docker-compose.yml up livekit

# Terminal 2: Agent
python -m evatar_framework.runtime.agent dev

# Terminal 3: Web API and console
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`, add remote providers, test each endpoint, and set
one enabled default for ASR, LLM, and TTS. New Agent jobs resolve these defaults
at startup. Disabling or deleting a default leaves that capability explicitly
unconfigured.

For FunASR, set `base_url` to its OpenAI-compatible batch API (including `/v1`) and
`websocket_url` to the official realtime endpoint, normally `ws://127.0.0.1:10095`. For
CosyVoice2, set `base_url` to its official FastAPI server, normally
`http://127.0.0.1:50000`, and select the synthesis mode. Zero-shot modes use an HTTP(S)
`prompt_audio_url`; the framework never reads a local prompt file.

FunASR and CosyVoice2 run in their own environments and terminals. EvatarFramework does not start
or supervise them. Application code still invokes only EvatarFramework APIs and runtime commands;
the LiveKit plugin classes are private composition details.

The Compose stack can start all framework-owned services:

```powershell
docker compose -f deploy/livekit/docker-compose.yml config
docker compose -f deploy/livekit/docker-compose.yml up --build
```

It contains only LiveKit, Agent, and Web. Provider URLs and encrypted credentials
are stored in the shared data directory.

## Console

The localhost-only console contains Overview, Providers, Audio Lab, Model Lab,
and Session Test. Credentials are AES-GCM encrypted and API responses expose only
masked state. Set `EVATAR_FRAMEWORK_SECRET_KEY` to a base64-encoded 32-byte key,
or allow the framework to create `data/secrets/master.key` with restricted local
permissions.

The browser owns microphone AEC, noise suppression, and automatic gain. Session
Test publishes exactly one microphone track and consumes versioned framework
events from `evatar.framework.session.events`.

## Development

```powershell
python -m ruff check src tests
python -m mypy src
python -m pytest -q
python -m compileall src tests
npm --prefix examples/browser-voice-client ci
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
```

See [architecture](docs/architecture.md) and the
[provider migration guide](docs/migration-to-framework.md).
