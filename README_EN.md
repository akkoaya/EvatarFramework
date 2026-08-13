# EvatarFramework

> A framework for building browser-first, real-time voice agents with provider-based model integration.

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

**[简体中文](README.md)** | **English**

## Overview

EvatarFramework provides the runtime and application surface for real-time voice interaction. It combines WebRTC sessions, a single `AgentSession` executor, provider records, encrypted local configuration, diagnostics, session events, and a browser operations console.

```text
microphone -> WebRTC -> Agent Worker -> AgentSession
           -> wake gate / VAD / turn handling
           -> streaming ASR -> streaming LLM -> sentence TTS
-> realtime audio track -> browser playback
```

The application uses EvatarFramework provider configuration and framework APIs. Realtime transport types stay inside the runtime integration layer.

## Features

- One `AgentSession` per browser room for turn detection, history, interruption, playback, and provider orchestration.
- Provider registry for ASR, LLM, and TTS with enabled/default selection, validation, diagnostics, and masked credentials.
- SQLite persistence with AES-GCM encrypted secrets and a configurable data directory.
- Browser voice console for provider management, audio diagnostics, model tests, session testing, transcripts, and latency metrics.
- Wake modes: `disabled`, `continuous`, and `wake_each_turn`.
- Versioned session events for partial/final transcripts, assistant text, playback, interruptions, failures, and pipeline metrics.
- A dual-track performance benchmark (stage fixtures + scripted realtime sessions) with latency budgets and regression comparison.
- OpenAI-compatible HTTP integration for external LLM and speech services.
- Optional in-process local speech adapters from [EvatarFramework-plugins](https://github.com/akkoaya/EvatarFramework-plugins).

## Differentiation

- **Reproducible performance benchmarks with budget gates**: stage fixtures and
  scripted realtime sessions drive the same production STT/LLM/TTS adapters,
  collecting ASR first-transcript latency, LLM TTFT, TTS TTFB, and
  end-to-end first playback at p50/p95. JSONL reports and a read-only API make
  runs comparable; budget files are generated from a real baseline and
  `compare` can act as a local or CI regression gate. Most open-source voice
  agents either do not measure or report full-duration time as first response.
- **Honest latency semantics**: docs, session events, and benchmarks share one
  definition set. `duration_ms` is a throughput/diagnostic value, and published
  numbers must include hardware, model combo, input, and cold/warm state.
- **Edge CPU-first pipeline**: streaming sherpa-onnx Zipformer, Ollama, and
  MeloTTS VITS run as local/in-process adapters without GPU inference services
  or a second conversation state machine.
- **Auditable session event contract**: versioned session event v1,
  partial/final transcripts, streamed assistant text, interruptions,
  recoverable errors, pipeline metrics, and correlation IDs span one turn;
  applications depend on framework events while model providers stay swappable.
- **One surface for configuration, diagnostics, and sessions**: encrypted
  credentials, defaults, connection/response tests, health checks, and session
  tests share the same provider records, from `/providers` and `/models` to
  `/session` and `/benchmarks`.

## Agent Features

- **Multi-turn conversation**: one `AgentSession` per session room. Final user
  transcripts and assistant replies accumulate in the session `chat_ctx`, so
  continuous multi-turn dialogue works natively; partial transcripts are
  projected to the client and never enter conversation history.
- **Context window**: the framework does not impose a hard limit or trim
  history; the effective window is decided by the model and serving stack. The
  current Ollama `qwen2.5:1.5b-instruct-q4_K_M` model supports 32768 tokens,
  while the effective value depends on Ollama `num_ctx` / `keep_alive`.
  `memory_enabled` currently enables profile storage only and does not inject
  cross-session memory into the LLM prompt.
- **Wake and turn control**: `disabled`, `continuous`, and `wake_each_turn`
  modes with default wake word `Hi_Eva`; Silero VAD for speech activity,
  dynamic endpointing (`0.3s–2.0s`, alpha `0.9`), VAD interruption (`0.3s`),
  and `1.0s` false-interruption recovery.
- **Streaming voice pipeline**: streaming ASR partial/final transcripts,
  streamed LLM tokens projected before playback, and sentence-segmented TTS
  that plays each chunk as soon as it is synthesized.
- **Versioned session events**: session event v1 covers partial/final
  transcripts, assistant text, playback start/stop, interruptions,
  `stage_failed`, `pipeline_metric`, and correlation IDs over a reliable data
  topic.
- **Browser controls**: clients can send `interrupt`, `text`, and `end`
  commands; `text` injects a text input and triggers a reply.
- **Recoverable errors**: provider timeouts and 5xx responses publish
  structured `agent_error` / `stage_failed` events and return the session to
  listening instead of destroying it.
- **Health, diagnostics, and benchmarks**: `/api/voice/health` reports
  media server, Worker, ASR, LLM, and TTS readiness; telemetry JSONL records stage
  durations; `/benchmarks` shows the dual-track benchmark and budget gates.
- **Swappable providers**: each of ASR, LLM, and TTS has an enabled default
  provider; credentials are encrypted, and configuration, tests, and sessions
  share the same records.

## Real-time latency semantics

### Measured baseline (2026-08-13)

Stage-track benchmark `benchmark run --track stage --repeat 5` with two Chinese
utterances synthesized by the local TTS (16 kHz mono PCM16, peak-normalized to
0.6):

| Stage | First response p50 | First response p95 | Samples |
| --- | --- | --- | --- |
| ASR first transcript (`speech_started` → first transcript) | 59.35 ms | 79.75 ms | 10 |
| LLM TTFT (request → first text chunk) | 130.91 ms | 596.95 ms | 10 |
| TTS TTFB (sentence chunk → first audio frame) | 192.93 ms | 472.95 ms | 10 |

Environment: Windows 11 (26100), Intel i5-12600KF (16 threads), 32 GB RAM,
NVIDIA RTX 3070 Ti, Python 3.12; model combo: sherpa-onnx
`streaming-zipformer-zh-xlarge-int8-2025-06-30` (CPU) + Ollama
`qwen2.5:1.5b-instruct-q4_K_M` (GPU) + sherpa-onnx `vits-melo-tts-zh_en` (CPU).

## Performance Benchmark

The framework ships a reproducible dual-track benchmark with latency budgets:

```bash
python -m evatar_framework.benchmark init
python -m evatar_framework.benchmark run --track stage --repeat 5
python -m evatar_framework.benchmark run --track session --repeat 3
python -m evatar_framework.benchmark compare --base <baseline-run> --current <new-run>
```

Reports contain only measured values for the current machine and configuration;
budget targets are filled from a real baseline rather than preset numbers. See
[benchmark.md](docs/benchmark.md) for the full workflow and the optimization
loop.

## Repository Layout

```text
src/evatar_framework/              Framework packages and runtime
examples/browser-voice-client/     React/Vite operations console
deploy/livekit/                    Media server and service Compose files
deploy/windows/                    Windows startup helpers
docs/                              Architecture and usage guides
native/audio_gateway/              Optional Windows audio gateway
```

## Requirements

- Python 3.11+
- Node.js 18+
- Docker Desktop when using the included media server Compose deployment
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

Useful pages are `/providers`, `/audio`, `/models`, `/session`, and `/benchmarks`. Readiness is available at `/api/voice/health`.

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/architecture.md)
- [Getting started](docs/getting-started.md)
- [Provider integration](docs/provider-integration.md)
- [LiveKit session](docs/livekit-session.md)
- [Plugins integration](docs/plugins-integration.md)
- [Development](docs/development.md)
- [Migration guide](docs/migration-to-framework.md)
- [Performance benchmark](docs/benchmark.md)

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
