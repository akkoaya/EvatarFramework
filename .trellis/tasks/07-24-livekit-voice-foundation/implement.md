# Implementation Plan

1. Replace gateway protocol v1 with the shared protocol v2 schema, integer timestamps, stream epochs, typed control events, settings validation, and Python contract tests.
2. Add a WebRTC APM lock manifest and PowerShell bootstrap that supports a verified cache or offline source root, invokes the pinned GN target, and exposes an imported static target to CMake.
3. Split the native gateway into frame assembler, bounded queue, lifecycle, named-pipe, APM, and WASAPI components. Keep interfaces injectable for CTest fakes.
4. Implement fixed-endpoint shared/event-driven capture and render, exact 10 ms framing, actual render-reference submission, calculated stream delay, AEC3/NS/AGC2 configuration, and fail-closed device recovery.
5. Implement the asynchronous Python three-pipe client with handshake, decoding, backpressure, reconnection, telemetry, stale-epoch rejection, and playback cancellation.
6. Add the native `appliance-audio` LiveKit participant, local openWakeWord publication gate, data-message lifecycle synchronization, subscribed Agent rendering, and Barge-in cancellation.
7. Add deterministic WAV/delay/drift metric tooling, IPC fault tests, real local LiveKit smoke coverage, and long-running synthetic reports. Preserve browser behavior.
8. Run Ruff, mypy, pytest, CMake/CTest, Compose validation, and the available RTC smoke. Record APM download, target-device, and target-room checks as external release gates when unavailable.
9. Consolidate the Python Agent around LiveKit `AgentSession`: remove the parallel session/model pipeline, project avatar events from LiveKit callbacks, make AgentSession idle events authoritative for wake sleep, remove duplicate dependencies, and make FAISS the active speaker matcher when available.

## Validation Commands

- `python -m pytest -q`
- `python -m compileall src tests`
- `python -m mypy src` (once the package is present)
- `docker compose -f deploy/livekit/docker-compose.yml config`
- `cmake --build native/audio_gateway/build --config Release` on Windows with the pinned WebRTC toolchain
- `ctest --test-dir native/audio_gateway/build -C Release --output-on-failure`

## Review Gates

- Model implementations must use LiveKit Agents STT/TTS/LLM contracts or official plugins; no parallel Evatar model/session protocols are allowed.
- AgentSession is the only owner of conversational state, playback, history, and Barge-in.
- No default log path may contain raw audio or full transcript payloads.
- Every persisted FAISS vector must have a valid SQLite mapping.
- Every real-time frame path must preserve 10 ms sequencing and expose drop/underrun metrics.
- CI must run without GPU, WASAPI, or a running LiveKit server by using test doubles.

## Implementation Status

Completed:

- Python package, settings, structured redacting logs, errors, audio/event contracts, and tests.
- LiveKit 1.6.6 AgentSession with Silero VAD, OpenAI-compatible local STT/LLM/TTS endpoints, Barge-in settings, and RTC smoke coverage.
- Agent-side browser openWakeWord gate with participant-token mode selection and offline model preparation command.
- SQLite identity/memory stores, FAISS-compatible speaker index, ECAPA provider boundary, registration lifecycle, anonymous session clustering, and deletion APIs.
- Local browser build, token/API service, Docker LiveKit deployment, Windows launcher, and cross-layer spec.

Current milestone work:

- Implemented fixed-endpoint shared/event-driven WASAPI capture/render, AEC3/NS/AGC2 wrapper calls, three ACL-restricted named pipes, device recovery, render cancellation, and configurable bounded queues.
- Implemented protocol v2, asynchronous Python reconnect/control handling, native openWakeWord gating, `appliance-audio` LiveKit publication/rendering, and Agent playback/interruption signals.
- Added the immutable WebRTC lock, complete-static-library GN overlay, online/offline bootstrap, C ABI, native APM WAV runner, acoustic report tooling, soak report tooling, and schemas.
- Consolidated orchestration on LiveKit `AgentSession`, removed the parallel session/model protocols, projected typed lifecycle events onto `evatar.session.events`, made LiveKit idle state authoritative for wake sleep, disabled duplicate Agent-side AGC, and made FAISS the active matcher when installed.
- Verified Ruff, strict mypy, 38 Python tests, MSVC build, five CTests, Compose, browser build, PowerShell parsing, device enumeration, and a real local LiveKit audio-track smoke test.

External qualification gates:

- Build the pinned official WebRTC checkout and link the complete APM artifact; canonical googlesource access was unavailable in this environment, so the APM-on compilation/runtime path could not be executed here.
- Run the acoustic threshold suite, real Barge-in, endpoint unplug/recovery, two/eight-hour stability, and resource measurements on the target appliance and room.

Remaining after this milestone:

- Package and validate the sherpa-onnx, CosyVoice, and llama.cpp model workers against their OpenAI-compatible endpoints on the target NVIDIA appliance.
- Connect live ECAPA utterance extraction and memory summarization to AgentSession callbacks; current stores/providers and API lifecycle are implemented but not fed by production speech segments.
- Run acoustic ERLE/NS/AGC measurements, real microphone Barge-in, long-duration device recovery, and GPU latency tests on target hardware.
