# LiveKit Browser Voice Foundation

## Goal

Deliver a local-first, low-latency voice interaction foundation for a future browser-rendered digital human. Chrome on Windows is the only active audio terminal for this milestone; all backend and model services run in Docker Desktop/WSL2. The milestone must complete a real Mandarin-first, English-capable streaming conversation without implementing avatar rendering or lip-sync.

## Background and Constraints

- The target host is Windows x64 with an Intel i5-12600KF, 32 GB RAM, and an NVIDIA RTX 3070 Ti with 8 GB VRAM.
- Chrome captures and renders audio through the LiveKit Web SDK and supplies browser-native echo cancellation, noise suppression, and automatic gain control.
- The default development path runs Agent, web/API, Streaming Paraformer, and CosyVoice2 directly on Windows. Ollama provides the local LLM API. Docker Compose remains an optional deployment path.
- The selected model stack is sherpa-onnx Streaming Paraformer on CPU, Qwen3.5-4B AutoRound W4A16 through vLLM on GPU, and CosyVoice2-0.5B with one fixed voice on GPU.
- The first release supports one active conversation. GPU memory must be measured rather than assuming that both GPU workers can use unrestricted memory.
- LiveKit Agents `AgentSession` remains the sole conversation executor. The application must not create a second VAD/STT/LLM/TTS or interruption pipeline.
- The existing Windows Native Gateway remains in the repository, disabled by default. Its WebRTC APM and hardware qualification are deferred and do not block this browser milestone.
- Runtime must work without Internet access after images and model artifacts have been prepared locally. Model data must live on D: or E:, not consume the constrained C: drive.

## Requirements

### Browser audio terminal

- The localhost Chrome page must request one microphone track with `echoCancellation`, `noiseSuppression`, and `autoGainControl` enabled, publish it to LiveKit, subscribe to Agent audio, and render it through the selected output device.
- Joining must require an explicit user action so microphone permission and audio autoplay policies are satisfied.
- The page must expose connection, listening, thinking, speaking, interrupted, and error states without implementing a rendered avatar.
- Browser and native audio modes must never be active in the same session. Native audio remains disabled in the default deployment.

### Streaming conversation

- Silero VAD and LiveKit Agents must own speech detection, endpointing integration, turn lifecycle, Barge-in, playback cancellation, and conversation history.
- sherpa-onnx must use an online Streaming Paraformer artifact, execute on CPU, and emit both partial and final recognition events through a LiveKit `stt.STT` adapter. An offline Paraformer or repeated whole-utterance transcription is not acceptable as the primary ASR path.
- The selected Paraformer artifact must support Mandarin and embedded English, be pinned by immutable model identity and checksum, and be validated against representative mixed-language fixtures.
- Qwen3.5-4B must run through a pinned vLLM-compatible AutoRound W4A16 Safetensors snapshot. The initial target is a 4096-token context, one request at a time, and measured GPU memory reservation that leaves sufficient capacity for TTS.
- CosyVoice2-0.5B must run as a streaming worker with one configured fixed voice. Speaker conditioning must be prepared at startup rather than recomputed for every utterance.
- LLM and TTS streaming must reach `AgentSession` through LiveKit interfaces or an official compatible plugin. Model unavailability and timeout must surface as structured errors.
- Wake modes are `disabled`, `continuous`, and `wake_each_turn`; the browser can select an installed wake-word model for active wake modes, while detection remains Agent-side. Barge-in must stop TTS playback promptly even before final ASR text is available.

### Local and optional Docker deployment

- Local services must use stable localhost endpoints and independently testable health checks. The retained Compose deployment may still define LiveKit, Agent, Streaming Paraformer, vLLM/Qwen, CosyVoice2, and web/API services.
- Container-to-container model URLs must use Compose service names. Host-only `127.0.0.1` defaults must not be used from inside the Agent container.
- Paraformer must be CPU-only. Qwen and CosyVoice must explicitly request the NVIDIA runtime and expose measurable GPU/CPU/RAM usage.
- Model files and generated caches must use configurable bind mounts on D: or E:. Images and containers must not silently download models at runtime.
- The deployment must fail clearly when GPU access, a model artifact, fixed voice data, or a required service is unavailable.

### Digital-human compatibility

- Preserve the typed `evatar.session.events` projection for wake, VAD/speech, speaker, TTS playback, interruption, and session lifecycle events.
- Event messages must include monotonic timing/correlation fields and must not include raw audio or full transcripts by default.
- Avatar rendering, character assets, facial animation, lip-sync generation, and viseme extraction remain out of scope for this milestone.

### Existing optional capabilities

- Existing speaker registration, FAISS identity storage, session guest labeling, and structured memory code remain supported but are not model-deployment release blockers.
- Raw audio and complete transcripts must remain memory-only unless a future explicit diagnostic mode is approved.

## Acceptance Criteria

- [ ] `docker compose up` starts healthy LiveKit, Agent, web/API, Streaming Paraformer, Qwen3.5-4B, and CosyVoice2 services using locally prepared artifacts.
- [ ] Chrome on localhost obtains microphone permission through a user gesture, publishes exactly one processed audio track, receives Agent audio, and completes a real bidirectional conversation.
- [ ] Streaming Paraformer emits observable partial results before endpoint completion and a final result afterward for Mandarin and Mandarin-with-English fixtures.
- [ ] LiveKit Agents performs Barge-in while TTS is playing and Chrome stops stale Agent audio without waiting for final ASR text.
- [ ] CosyVoice2 produces streamed PCM with the configured fixed voice consistently across requests and reports first-audio latency.
- [ ] Qwen3.5-4B uses the selected AutoRound W4A16 snapshot and configured context, streams tokens, and coexists with CosyVoice2 without GPU OOM during a 30-minute single-session soak.
- [ ] End-to-end metrics report speech-start-to-partial-ASR, final-ASR, first-LLM-token, first-TTS-audio, playback start, interruption latency, and service errors.
- [ ] The browser exposes connection/listening/thinking/speaking/interrupted/error states and receives typed future-avatar events without implementing character rendering.
- [ ] After model artifacts and images are cached, disconnecting external network access does not prevent local conversation startup or operation.
- [ ] Standard Python tests, type checks, browser build/tests, Compose validation, model adapter tests, and a real local LiveKit integration smoke pass.
- [ ] Native Gateway remains disabled by default and no native APM/hardware result is claimed by this milestone.

## Out of Scope

- Actual digital-human rendering, lip-sync, visemes, facial animation, character assets, or scene composition.
- Native WASAPI audio as an active runtime path, WebRTC APM completion, or target-room acoustic qualification.
- Multiple concurrent conversations, multi-GPU scheduling, or production multi-tenant hosting.
- LAN/public browser access, public authentication, or cloud LiveKit deployment.
- Training or fine-tuning Paraformer, Qwen, or CosyVoice.
- Runtime voice cloning or user-selectable voices; the milestone uses one fixed authorized voice.
- Strong authentication based on speaker identity, raw-audio persistence, or complete-transcript persistence.
