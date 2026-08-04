# EvatarFramework

EvatarFramework is an edge-oriented, LiveKit-native framework for building
real-time voice agents. It provides the session runtime, provider contracts,
local CPU speech adapters, a small operations console, and the events needed by
a browser or native client.

The framework uses a cascading voice pipeline:

```text
microphone -> LiveKit WebRTC -> Agent Worker -> AgentSession
           -> wake gate -> Silero VAD / turn handling
           -> streaming ASR -> streaming LLM text -> sentence TTS
           -> LiveKit audio track -> client playback
```

`AgentSession` is the only conversation executor. It owns turn detection,
conversation history, STT/LLM/TTS orchestration, playback, interruption, idle
timeouts, and provider retry boundaries. Framework events and telemetry observe
that session; they do not create a second audio queue or conversation state
machine.

## Current Stack

| Layer | Current implementation | Runtime boundary |
| --- | --- | --- |
| Media transport | LiveKit Server `v1.13.4`, WebRTC, `livekit-client` `2.15.x` | Docker or an externally managed LiveKit server |
| Agent runtime | Python LiveKit Agents `1.6.x`, one `AgentSession` per room | Evatar Agent Worker |
| Turn handling | Silero VAD, dynamic endpointing, VAD interruption, optional `Hi_Eva` wake word | Agent Worker |
| ASR | sherpa-onnx streaming Chinese Zipformer, CPU/ONNX | Loaded in the Agent Worker from local model files |
| LLM | OpenAI-compatible chat streaming, commonly Ollama with `qwen2.5:1.5b-instruct-q4_K_M` | External LLM endpoint |
| TTS | sherpa-onnx MeloTTS VITS, CPU/ONNX | Loaded in the Agent Worker from local model files |
| Web console | React, Vite, TanStack Query, LiveKit Client | Served by FastAPI or run with Vite |

The current MeloTTS adapter is sentence-level streaming: LLM text is forwarded
as soon as a natural sentence boundary is available, but the VITS model itself
does not produce acoustic chunks like an autoregressive streaming TTS model.

## What Evatar Owns

- Versioned provider records, encrypted credentials, validation, and diagnostics.
- LiveKit token creation, unique browser rooms, Agent dispatch, and reconnect
  handling.
- Wake-word gating, VAD turn boundaries, barge-in cancellation, and playback
  lifecycle.
- Streaming partial/final transcripts, assistant text projection, stage metrics,
  correlation IDs, recoverable errors, and `/api/voice/health`.
- A product-neutral local console for inspecting providers and exercising a
  complete voice session.

Model services remain outside the framework. Evatar does not start or supervise
Ollama, model download jobs, CUDA processes, or a second ASR/TTS server.

## Repository Layout

```text
src/evatar_framework/              Python framework and runtime
examples/browser-voice-client/     React operations console
deploy/livekit/                     LiveKit, Agent, and Web compose stack
deploy/windows/                     Windows startup helper
docs/                               Architecture and migration notes
native/audio_gateway/               Optional Windows native audio gateway
```

## Requirements

- Python 3.11 or newer.
- Node.js 18 or newer and npm or pnpm for the browser console.
- Docker Desktop if LiveKit is run with the included Compose file.
- Ollama or another OpenAI-compatible streaming chat endpoint.
- Local sherpa-onnx ASR and MeloTTS model assets.
- The separately versioned `EvatarFramework-plugins` package for the local
  sherpa adapters.

The local speech path does not require PyTorch, CUDA, FunASR, or CosyVoice.

## Install

From the framework repository:

```powershell
python -m pip install -e ".[dev,runtime]"
python -m pip install -e D:\Project\MyProject\EvatarFramework-plugins
```

Install the browser dependencies when developing the console:

```powershell
npm --prefix examples/browser-voice-client ci
```

Set `EVATAR_FRAMEWORK_DATA_DIR` to a writable directory for direct Python runs.
When using Compose, `EVATAR_FRAMEWORK_DATA_ROOT` selects the host directory
mounted at `/data`. The first run creates the SQLite provider database and an
AES-GCM master key there. For a stable deployment, set
`EVATAR_FRAMEWORK_SECRET_KEY` to a base64-encoded 32-byte key instead.

## Configure Providers

Start the LLM endpoint separately. For the default local Ollama setup:

```powershell
ollama serve
ollama pull qwen2.5:1.5b-instruct-q4_K_M
```

Open the console at `http://127.0.0.1:8000/providers`, create one enabled
default for each capability, and run the built-in provider tests.

Recommended local provider records:

| Capability | Adapter | Base URL | Required settings |
| --- | --- | --- | --- |
| ASR | `sherpa-onnx-streaming` | `local://sherpa-onnx` | `tokens_path`, `encoder_path`, `decoder_path`, `joiner_path`, `model_type`, `sample_rate=16000` |
| LLM | `openai-chat` | `http://127.0.0.1:11434/v1` | model name, API key value such as `local` |
| TTS | `sherpa-melo-tts` | `local://sherpa-melo-tts` | VITS model, lexicon, tokens, date/number/phone FST files |

For the current large Zipformer export, set `model_type` to the value required
by that export (for example `zipformer2`). The model type is explicit and is
never inferred from a filename. The TTS model uses the official
`vits-melo-tts-zh_en` asset layout; its sample rate is read from the model.

The default wake word is `Hi_Eva`. Set `EVATAR_FRAMEWORK_WAKE_MODE=disabled` to
pass microphone audio directly to VAD, or use `continuous` / `wake_each_turn`
when a wake word is desired.

## Run

### Separate terminals

```powershell
# Terminal 1: LiveKit Server
docker compose -f deploy/livekit/docker-compose.yml up livekit

# Terminal 2: LiveKit Agent Worker
python -m evatar_framework.runtime.agent dev

# Terminal 3: FastAPI and the built console
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
```

Build the console before opening the FastAPI-served UI:

```powershell
npm --prefix examples/browser-voice-client run build
```

Then open `http://127.0.0.1:8000`. During frontend development, run Vite
instead and keep the API on port 8000:

```powershell
pnpm --dir examples/browser-voice-client dev --host 127.0.0.1 --port 3000
```

The Compose stack can build and run LiveKit, Agent, and Web together:

```powershell
docker compose -f deploy/livekit/docker-compose.yml up --build
```

The Compose build expects `EvatarFramework-plugins` at the sibling path used by
`additional_contexts`. It still does not start Ollama or download speech models.

### Useful endpoints

| Endpoint | Purpose |
| --- | --- |
| `/` | Built operations console |
| `/providers` | Provider configuration and connection tests |
| `/audio` | Audio input/output diagnostics |
| `/models` | Provider model tests |
| `/session` | LiveKit voice session, transcripts, and latency metrics |
| `/health` | API process health |
| `/api/voice/health` | LiveKit, Worker, ASR, LLM, and TTS readiness |

The browser publishes one microphone track with AEC, noise suppression, and
automatic gain control. It waits for an `agent-*` participant before reporting
the session as ready. Reliable version-1 session events carry partial/final
transcripts, playback state, interruptions, stage failures, and pipeline
metrics.

## Development Checks

```powershell
python -m ruff check src tests
python -m mypy src
python -m pytest -q
python -m compileall src tests
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
```

See [the architecture guide](docs/architecture.md) for layer boundaries and
[the migration guide](docs/migration-to-framework.md) for provider changes.

## Explicit Non-Goals

The current framework is a browser-first cascading voice agent. It does not yet
provide function tools or MCP, multi-agent handoff, LiveKit RealtimeModel
end-to-end speech-to-speech, a LiveKit Avatar plugin, automatic model-service
management, or Qwen Audio background-agent queues.

## Acknowledgements

EvatarFramework uses or learns from the following open-source projects and
documentation:

- [LiveKit Agents](https://docs.livekit.io/agents/) for WebRTC rooms,
  `AgentSession`, provider interfaces, turn handling, interruption, and metrics.
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for CPU/ONNX streaming
  Zipformer ASR and MeloTTS VITS inference.
- [MeloTTS](https://github.com/myshell-ai/MeloTTS) for the voice model and
  official text-to-speech assets.
- [Ollama](https://github.com/ollama/ollama) for the local OpenAI-compatible LLM
  endpoint used in edge deployments.
- [openWakeWord](https://github.com/dscripka/openWakeWord) for wake-word
  detection integration.
- [CoreWorxLab/local-livekit-plugins](https://github.com/CoreWorxLab/local-livekit-plugins)
  for local LiveKit plugin boundary and adapter design references.
- [Hugging Face speech-to-speech](https://github.com/huggingface/speech-to-speech)
  and [Qwen Audio Agent](https://github.com/QwenAudio/qwen-audio-agent) for
  streaming, cancellation, and voice-agent architecture references.
- [awesome-digital-human-live2d](https://github.com/wan-h/awesome-digital-human-live2d)
  for digital-human and Live2D interaction references used by downstream UI work.

Please consult each upstream project for its license and model-asset terms.
