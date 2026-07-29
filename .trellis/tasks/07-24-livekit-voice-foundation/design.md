# Technical Design

## Current Milestone

Run Chrome as the sole Windows audio terminal. During development, run CosyVoice2 and the Python services directly on Windows and use Ollama for the local LLM API; retain Docker Compose as an optional deployment. Deliver the streaming voice loop and retain stable events for a future browser-rendered avatar; do not implement avatar rendering in this milestone.

## Runtime Topology

1. Chrome owns microphone permission, browser WebRTC AEC/NS/AGC, LiveKit publication, Agent audio subscription, and speaker playback.
2. The web/API service serves the local page, issues LiveKit tokens, exposes safe configuration and health state, and never proxies media frames.
3. LiveKit Server transports browser media, Agent media, and typed data events.
4. The LiveKit Agent owns `AgentSession`, Silero VAD, wake/session behavior, STT/LLM/TTS orchestration, playback, Barge-in, history, and event projection.
5. The sherpa-onnx worker runs an online Streaming Paraformer recognizer on CPU and exposes partial/final results through a thin LiveKit STT adapter.
6. Ollama serves Qwen3.5-4B through its local OpenAI-compatible streaming API. The retained Compose profile may use the pinned vLLM-compatible AutoRound snapshot.
7. The CosyVoice2 worker runs directly in the Windows `CosyVoice2` Conda environment on GPU, loads one fixed speaker condition at startup, and streams audio through a LiveKit TTS adapter.

All backend services share a private Compose network. Only LiveKit media ports and the localhost web/API port are published to Windows. Model worker ports remain internal unless an explicit diagnostics profile publishes them.

## LiveKit Boundaries

- `AgentSession` remains the only conversation state machine. Application code must not implement a parallel turn controller, text history, playback queue, or interruption detector.
- Silero remains the VAD used by LiveKit. The Paraformer adapter consumes the audio stream and translates recognizer partial/final output into LiveKit STT events; it does not own session endpoint policy.
- vLLM uses the official LiveKit OpenAI-compatible LLM path where compatible.
- CosyVoice2 uses a minimal `livekit.agents.tts.TTS` adapter if its worker cannot satisfy the official OpenAI-compatible streaming audio contract. The adapter only translates transport/events and does not orchestrate turns.
- Browser wake gating controls when audio reaches `AgentSession`. Barge-in remains VAD-driven, so it does not wait for a final transcript.
- Typed `evatar.session.events` messages remain a stateless projection of authoritative LiveKit callbacks for the future avatar page.

## Audio Data Flow

Chrome creates one microphone track with browser acoustic processing enabled. LiveKit transports Opus media to the Agent; no server-side AEC, NS, or AGC is applied. Agent TTS output returns through a LiveKit audio track and Chrome renders that track once. On interruption, `AgentSession` cancels speech and LiveKit flushes the active playout path; the page discards stale UI playback state using event/session correlation IDs.

The browser must not start Native Gateway or publish a second microphone track. The existing native code remains buildable but is outside the active Compose graph and default launcher.

## Model Contracts

### Streaming Paraformer

- Pin an online sherpa-onnx Streaming Paraformer model, tokens, runtime version, source URL, license, and SHA-256 values in a model manifest.
- Run with CPU execution providers and bounded decoder threads appropriate for the i5-12600KF.
- Preserve recognizer state across chunks and emit partial text only when it changes; emit a final event on recognizer endpoint/finalization.
- Validate Mandarin and embedded English with fixed audio fixtures. Do not substitute an offline model under the same service identity.

### Qwen3.5-4B

- Pin a vLLM revision and a compatible approved AutoRound W4A16 Safetensors snapshot.
- Begin with a 4096-token context, one sequence, and a conservative vLLM GPU memory reservation. Determine the final reservation by loading CosyVoice first and preserving a measured VRAM reserve.
- Expose streaming chat completions, readiness only after the model is loaded, and bounded request/idle timeouts.

### CosyVoice2

- Pin CosyVoice2 code/runtime, the 0.5B model artifacts, licenses, and checksums.
- Configure one authorized fixed voice. Precompute/cache its conditioning during worker startup and reject runtime voice-selection or cloning requests.
- Stream PCM/audio chunks as soon as available and expose sample rate, first-audio latency, synthesis duration, and structured errors.

## Resource and Startup Policy

Model artifacts use configurable D:/E: bind mounts. Startup never downloads artifacts. Health states distinguish process alive, model loading, ready, degraded, and failed. CosyVoice becomes ready before vLLM is considered healthy, preventing Qwen from consuming all VRAM first. Paraformer is CPU-only and receives an explicit thread limit. The initial concurrency limit is one conversation.

The deployment records GPU memory after each model load and under combined generation/synthesis. If AutoRound W4A16 plus CosyVoice exceeds the 8 GB envelope, reduce vLLM GPU memory utilization and context limits before changing the selected models.

## Persistence, Privacy, and Events

SQLite/FAISS identity and structured memory stores remain mounted under the configurable data directory. Raw audio and full transcripts are not persisted or logged by default. Event projection includes session/component correlation and monotonic timing but not transcript bodies or PCM. Speaker and memory production integration remains independent of model worker readiness.

## Rollout and Rollback

- Browser mode is the only enabled deployment profile in this milestone.
- Each model worker can be replaced with a deterministic contract stub for CI and LiveKit integration tests.
- Model workers use immutable manifests and mounts, so rollback selects the prior image/model manifest without changing AgentSession contracts.
- Native Gateway remains disabled and documented as deferred. Re-enabling it requires its separate APM and hardware qualification gates.
