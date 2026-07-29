# Implementation Plan

## Completed Foundation

- Python settings, structured redacting logs, errors, audio contracts, identity/memory stores, speaker-store boundaries, and tests.
- LiveKit Agents 1.6.6 `AgentSession` with Silero VAD, wake modes, Barge-in configuration, typed future-avatar event projection, and RTC smoke coverage.
- Local browser client, token/API service, LiveKit container, and browser AEC/NS/AGC track creation.
- Optional Native Gateway, protocol v2, Python native participant, WASAPI/APM boundary, and native test harness. This path is retained but deferred and disabled.

## Delivery Order

Current development override: first qualify the Windows-local CosyVoice2 worker at `127.0.0.1:9002` and Ollama at `127.0.0.1:11434/v1`. Keep Compose artifacts functional but do not block the browser voice loop on building the CosyVoice image.

1. Replace the native-audio milestone assumptions in runtime configuration, README, health reporting, and launch scripts with a browser-default deployment profile. Keep native code optional and disabled.
2. Add an immutable model manifest covering sherpa-onnx/runtime, online Streaming Paraformer files, vLLM/Qwen3.5-4B AutoRound W4A16 Safetensors, CosyVoice2-0.5B, fixed voice conditioning, licenses, source identities, sizes, and SHA-256 values. Add a preparation command that downloads/verifies artifacts explicitly before runtime; runtime containers remain offline-safe.
3. Implement the CPU sherpa-onnx Streaming Paraformer worker and a LiveKit `stt.STT` streaming adapter. Cover chunked input, changing partials, finalization, endpoint/reset, cancellation, malformed audio, worker timeout, and restart behavior with fakes and fixed Mandarin/English fixtures.
4. Add a pinned official vLLM image and Qwen3.5-4B AutoRound W4A16 service configuration. Validate OpenAI-compatible token streaming, context limits, cancellation, health-after-load, and bounded GPU memory utilization.
5. Add a pinned CosyVoice2 GPU image/worker with one fixed voice prepared at startup. Implement the minimal LiveKit TTS adapter required for streamed audio, cancellation, sample-format validation, and structured failures.
6. Expand Compose to include LiveKit, Agent, web/API, ASR, LLM, and TTS services. Add private service-name URLs, D:/E: artifact/data mounts, GPU reservations, CPU/thread limits, health checks, dependency ordering, offline operation, and deterministic stub profiles for CI.
7. Wire the selected adapters into `AgentSession` without adding another orchestration layer. Preserve Silero VAD, browser wake gating, reliable `evatar.session.events`, conversation history, playback, and LiveKit-owned Barge-in.
8. Complete the Chrome terminal behavior: explicit start gesture, microphone/output selection where supported, exactly one local audio track, Agent audio rendering, interruption-safe state updates, reconnect/error UI, and cleanup on stop/unload. Do not implement avatar rendering or lip-sync.
9. Add end-to-end telemetry for partial/final ASR, first LLM token, first TTS audio, playback, interruption, model load, VRAM/RAM, and structured errors without logging raw audio or full transcripts.
10. Run real local integration and resource qualification: Mandarin/English streaming fixtures, Chrome conversation, TTS Barge-in, offline restart, service restart recovery, 30-minute combined GPU soak, and final browser/Compose/Python quality gates.

## Validation Commands

- `python -m ruff check src tests`
- `python -m mypy src`
- `python -m pytest -q`
- `python -m compileall src tests`
- `npm --prefix web run build`
- `docker compose -f deploy/livekit/docker-compose.yml config`
- `docker compose -f deploy/livekit/docker-compose.yml up --wait`
- Model-manifest checksum verification command added by step 2
- Streaming Paraformer fixture/partial-result command added by step 3
- Real LiveKit RTC and Chrome smoke commands added by steps 7-8
- Combined GPU/resource soak command and report added by step 10

## Review Gates

- `AgentSession` is the only owner of turn state, history, playback, and Barge-in.
- The ASR path proves genuine online partial decoding; it must not relabel offline utterance recognition as streaming.
- Browser AEC/NS/AGC is the only active acoustic-processing layer. Native APM and Agent input AGC remain disabled.
- The default Compose graph publishes no model ports beyond localhost needs and performs no runtime model downloads.
- Qwen and CosyVoice coexist within the measured 8 GB GPU envelope. GPU layer reduction is preferred over OOM-prone startup.
- Fixed voice data is immutable, authorized, loaded once, and not exposed as a cloning API.
- Logs/events contain correlation and latency fields but no raw PCM or full transcript by default.
- CI remains runnable without GPU, microphone, LiveKit, or model weights through contract-faithful fakes; real hardware/model tests are separate required deployment gates.

## Rollback Points

- Keep the current deterministic OpenAI-compatible model stubs until each real worker passes its adapter contract tests.
- Each worker image and model manifest is independently pinned and can roll back without changing AgentSession.
- Keep Native Gateway code and tests unchanged except for default-disable configuration/documentation; do not delete the future native path.
- If Qwen/CosyVoice cannot coexist in 8 GB, reduce vLLM GPU memory utilization and context limits before changing model families.

## Deferred Work

- Browser avatar renderer, character assets, lip-sync/viseme generation, facial animation, and scene integration.
- Production ECAPA utterance extraction and session-summary generation from real AgentSession speech segments.
- Native Gateway WebRTC APM artifact linking, real acoustic qualification, endpoint recovery, and long-duration native hardware tests.
- Multi-session concurrency and production network/authentication deployment.
