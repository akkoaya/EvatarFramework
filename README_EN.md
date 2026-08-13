# EvatarFramework

> A LiveKit-native framework for building browser-first, real-time voice agents with provider-based model integration.

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LiveKit Agents](https://img.shields.io/badge/livekit--agents-1.6.x-FF6B35)](https://docs.livekit.io/agents/)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

**[简体中文](README.md)** | **English**

## Overview

EvatarFramework provides the runtime and application surface for real-time voice interaction. It combines LiveKit WebRTC sessions, a single `AgentSession` executor, provider records, encrypted local configuration, diagnostics, session events, and a browser operations console.

```text
microphone -> LiveKit WebRTC -> Agent Worker -> AgentSession
           -> wake gate / VAD / turn handling
           -> streaming ASR -> streaming LLM -> sentence TTS
           -> LiveKit audio track -> browser playback
```

The application uses EvatarFramework provider configuration and framework APIs. LiveKit types stay inside the runtime integration layer.

## Features

- One `AgentSession` per browser room for turn detection, history, interruption, playback, and provider orchestration.
- Provider registry for ASR, LLM, and TTS with enabled/default selection, validation, diagnostics, and masked credentials.
- SQLite persistence with AES-GCM encrypted secrets and a configurable data directory.
- Browser voice console for provider management, audio diagnostics, model tests, session testing, transcripts, and latency metrics.
- Wake modes: `disabled`, `continuous`, and `wake_each_turn`.
- Versioned session events for partial/final transcripts, assistant text, playback, interruptions, failures, and pipeline metrics.
- OpenAI-compatible HTTP integration for external LLM and speech services.
- Optional in-process local speech adapters from [EvatarFramework-plugins](https://github.com/akkoaya/EvatarFramework-plugins).

## Real-time latency semantics

The current edge-oriented pipeline uses streaming sherpa-onnx Zipformer ASR, a
streaming Ollama LLM, and sherpa-onnx MeloTTS VITS. Interactive performance is
reported by time to the first useful result, not by the time required to finish
an entire utterance or response:

| Stage | Primary real-time metric | Start | End |
| --- | --- | --- | --- |
| ASR | First Transcript Latency | LiveKit `speech_started` | first non-empty interim or final transcript |
| LLM | Time to First Token (TTFT) | LLM request | first displayable token |
| TTS | Time to First Audio (TTFB) | first TTS text chunk submitted | first PCM / audio frame |
| End to end | First-playback latency | user speech ends | reply audio starts playing |

`duration_ms` is the full processing duration of a stage. It is useful for
throughput, resource, and failure analysis, but it is not ASR first-transcript
latency, LLM TTFT, or TTS TTFB. ASR final/EOU latency is tracked separately and
describes how quickly an utterance is finalized.

MeloTTS VITS is not acoustic frame-level streaming. EvatarFramework consumes LLM
tokens as a stream, segments them at natural sentence boundaries, and submits
each chunk for offline VITS synthesis. TTS TTFB therefore measures the first
sentence chunk from submission to its first audio frame, not the time to
synthesize the complete answer.

Use `/session` to collect real browser-session measurements. Model-test results
for a complete WAV file or a complete synthesis request must not be presented as
first-response latency. Record the model, hardware, input, chunk size, and
cold/warm state whenever publishing benchmark values.

## Repository Layout

```text
src/evatar_framework/              Framework packages and runtime
examples/browser-voice-client/     React/Vite operations console
deploy/livekit/                    LiveKit and service Compose files
deploy/windows/                    Windows startup helpers
docs/                              Architecture and usage guides
native/audio_gateway/              Optional Windows audio gateway
```

## Requirements

- Python 3.11+
- Node.js 18+
- Docker Desktop when using the included LiveKit Compose deployment
- An Ollama or other OpenAI-compatible streaming LLM endpoint
- Provider endpoints or local assets for ASR and TTS

EvatarFramework does not install model weights, manage CUDA/PyTorch environments, or supervise third-party model services.

## Installation

```bash
git clone https://github.com/akkoaya/EvatarFramework.git
cd EvatarFramework
python -m pip install -e ".[dev,runtime]"
```

To use the optional local adapters:

```bash
git clone https://github.com/akkoaya/EvatarFramework-plugins.git
python -m pip install -e EvatarFramework-plugins
```

Install the console dependencies:

```bash
npm --prefix examples/browser-voice-client ci
```

## Configure Providers

Start the LLM endpoint separately. Example with Ollama:

```bash
ollama serve
ollama pull qwen2.5:1.5b-instruct-q4_K_M
```

Start the web application and open `/providers` to create enabled defaults for ASR, LLM, and TTS. Typical records are:

| Capability | Adapter | Base URL | Required settings |
| --- | --- | --- | --- |
| ASR | `sherpa-onnx-streaming` | `local://sherpa-onnx` | model paths, `model_type`, `sample_rate` |
| LLM | `openai-chat` | `http://127.0.0.1:11434/v1` | model and API key |
| TTS | `sherpa-melo-tts` | `local://sherpa-melo-tts` | VITS, lexicon, tokens, optional rule FST paths |

Set `EVATAR_FRAMEWORK_WAKE_MODE=disabled` for push-to-talk or continuous microphone input. Use `continuous` or `wake_each_turn` when a wake word is configured.

## Run

Use separate terminals:

```bash
# Terminal 1
docker compose -f deploy/livekit/docker-compose.yml up livekit

# Terminal 2
python -m evatar_framework.runtime.agent dev

# Terminal 3
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
```

Build the browser console once:

```bash
npm --prefix examples/browser-voice-client run build
```

Open `http://127.0.0.1:8000`.

Useful pages are `/providers`, `/audio`, `/models`, and `/session`. Readiness is available at `/api/voice/health`.

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/architecture.md)
- [Getting started](docs/getting-started.md)
- [Provider integration](docs/provider-integration.md)
- [LiveKit session](docs/livekit-session.md)
- [Plugins integration](docs/plugins-integration.md)
- [Development](docs/development.md)
- [Migration guide](docs/migration-to-framework.md)

## Quality Checks

```bash
python -m ruff check src tests
python -m mypy src
python -m pytest -q
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
```

## License

Apache License 2.0. See [LICENSE](LICENSE).
