# Technical Design

## Current Milestone

Close the native Windows audio path end to end through a real local LiveKit room. Model workers may be replaced with deterministic test audio. Browser behavior remains unchanged.

## Process Boundaries

1. `audio_gateway.exe` owns one fixed WASAPI capture endpoint, one fixed render endpoint, frame assembly, WebRTC AudioProcessing, bounded real-time queues, and three local named pipes. It never owns conversation state.
2. The Python appliance client converts gateway frames to LiveKit `AudioSource` frames, forwards subscribed agent audio back to the gateway, and emits edge wake events.
3. The Python LiveKit Agent owns VAD, wake/session state, STT/LLM/TTS orchestration, Barge-in, speaker identification, memory, and event publication.
4. A localhost web service serves the browser client, LiveKit token endpoint, health endpoint, registration operations, and configuration-safe controls.
5. LiveKit Server and optional model workers run locally under WSL2; all application boundaries use localhost contracts so model placement can change without changing the Agent.

## Audio Contract

`AudioFrame` contains `sample_rate=48000`, `channels=1`, signed PCM16 samples, integer monotonic nanoseconds, stream epoch, source, and sequence number. All real-time paths operate on exactly 10 ms frames. Protocol v2 has a fixed little-endian binary audio header and length-prefixed JSON control messages. A single codec module owns validation in both Python and C++.

The gateway uses shared event-driven WASAPI with Windows format conversion. Endpoint callbacks feed preallocated assemblers that emit 480-sample frames. Successfully scheduled render PCM is submitted to `ProcessReverseStream`; capture then uses `ProcessStream`, with delay derived from render padding, device period, and queue depth. APM enables AEC3, high-pass filtering, high-level NS, AGC2 adaptive digital, and limiter while disabling AGC1/analog gain.

Capture and render queues each hold at most 20 frames; render starts after a three-frame prebuffer. Capture overflow drops the oldest frame and exposes a sequence gap. Render overflow or sustained underrun cancels the playback epoch and clears stale frames. Device loss enters `degraded`, stops media, and retries only the configured endpoint from 250 ms to 5 s. Recovery rebuilds WASAPI/APM and increments the stream epoch.

Named pipes are `evatar.audio.capture`, `evatar.audio.render`, and duplex `evatar.audio.control`. They are local-only and ACL-restricted to the current user and LocalSystem. Disconnect stops media immediately; a protocol mismatch is fatal for that connection.

## Agent Contracts

- `livekit.agents.stt.STT`, `livekit.agents.tts.TTS`, and `livekit.agents.llm.LLM` are the only model extension contracts. Non-streaming local engines use LiveKit `StreamAdapter` implementations rather than an Evatar pipeline.
- `AgentSession` is the sole owner of turn orchestration, VAD/STT/LLM/TTS streaming, playback, interruption, conversation history, user/agent state, and idle lifecycle.
- `WakeDetector.accept(frame) -> WakeEvent | None`
- `SpeakerStore.register(user_id, embeddings)`, `match(embedding)`, `delete(user_id)`
- `MemoryStore.load(user_id)`, `write_summary(user_id, summary)`, `delete(user_id)`
- Avatar events are typed projections of `AgentSession` callbacks and native gateway signals. They must not introduce a second session executor or unbounded event queue.
- The native participant identity is `appliance-audio`. It publishes only after local openWakeWord activation and exchanges wake, sleep, playback, and interruption state with the Agent through LiveKit data messages.

The browser wake gate and native edge wake flag only control whether audio reaches `AgentSession`; `AgentSession` state events are authoritative for idle sleep and turn completion. Application code must not define a parallel STT/LLM/TTS protocol or session state machine.

## Persistence

- SQLite stores users, registration metadata, summaries, preferences, and schema version.
- FAISS stores normalized float32 embeddings with an explicit index-to-user mapping owned by `SpeakerStore`.
- When FAISS is installed, startup loads and validates the persisted index and matching executes through FAISS. NumPy search is permitted only as a dependency-free test fallback.
- Writes use a temporary index/database transaction followed by atomic replacement; startup validates mapping/index cardinality.
- Data paths come only from settings and are created beneath the configured application data directory.

## Security and Privacy

The localhost token endpoint uses a development secret from settings and never logs tokens. Audio and full transcripts remain in memory only unless an explicit future debug mode is added. User deletion removes profile, memory, and all associated FAISS vectors.

## Compatibility and Risks

- Pin LiveKit Agents and an immutable official WebRTC source revision in lock files/build metadata. A PowerShell bootstrap supports cached online acquisition and an explicit offline source root; CMake links the GN-built APM library and never downloads implicitly.
- The APM gateway must have a deterministic native build and a mocked IPC implementation for CI environments without WASAPI.
- CosyVoice may require WSL2 on Windows; its adapter remains a localhost/streaming contract and can switch worker placement.
- Browser mode relies on Chromium localhost secure-context behavior and browser-provided APM.
- Existing gateway protocol v1 has no production consumer and is replaced by v2 without compatibility support.
- Target hardware is not currently available. Fixture metrics and the qualification harness ship now; real ERLE, double-talk, latency, device recovery, and eight-hour stability remain an explicit release gate.
