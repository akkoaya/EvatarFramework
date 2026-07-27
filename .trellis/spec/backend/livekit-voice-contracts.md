# LiveKit Voice Contracts

## Scenario: Local Voice Pipeline

### 1. Scope / Trigger

Apply this spec when changing LiveKit connection settings, browser tokens,
audio frames, wake gating, model adapters, speaker persistence, or the native
audio gateway. These changes cross native audio, Python services, LiveKit, and
the browser, so boundary validation is mandatory.

### 2. Signatures

- `POST /api/token` accepts `identity: str` and `wake_mode: continuous | wake_each_turn`.
- `AudioFrame` is 48 kHz mono PCM16 with exactly 960 bytes per 10 ms frame.
- Native protocol v2 audio headers are 48-byte little-endian records: `EVAF`, version, header/payload sizes, `source:u16`, `flags:u16`, sample rate, channels, samples, `stream_epoch:u64`, `sequence:u64`, and monotonic nanoseconds.
- Native commands are `audio_gateway.exe --list-devices`, `audio_gateway.exe <capture-id> <render-id> [pipe-prefix] [queue-frames] [prebuffer-frames] [retry-initial-ms] [retry-maximum-ms]`, and `python -m evatar.native_client`.
- Model extensions implement `livekit.agents.stt.STT`, `livekit.agents.tts.TTS`, or `livekit.agents.llm.LLM`, or use an official LiveKit plugin. Evatar does not define a parallel model/session protocol.
- Avatar and telemetry consumers subscribe to reliable LiveKit data topic `evatar.session.events`. Version 1 payloads contain `event_id`, ISO-8601 `timestamp`, `session_id`, `kind`, `name`, and `payload`.
- Browser wake input is resampled by RoomIO to 16 kHz mono and processed in 80 ms frames.
- `SpeakerStore.register(user_id, embeddings)`, `match(embedding, threshold)`, and `delete(user_id)` own FAISS/metadata consistency.
- Runtime commands are `python -m evatar.agent dev`, `python -m uvicorn evatar.web_app:app`, and `python -m evatar.models download-wake --name <name>`.

### 3. Contracts

- Token attributes contain `wake_mode` and `client=browser`; the Agent must validate unknown values and fall back to settings.
- `EVATAR_LIVEKIT_API_KEY` and `EVATAR_LIVEKIT_API_SECRET` must match `LIVEKIT_KEYS` in Compose.
- The browser must request `echoCancellation`, `noiseSuppression`, and `autoGainControl`; Agent-side AEC must not be added.
- `AudioInputOptions.auto_gain_control` must be explicitly disabled because browser input already has Chromium AGC and native input already has gateway AGC2.
- The Windows gateway supplies the actual render reference before processing capture through AEC3, NS, and AGC2.
- The gateway owns three ACL-restricted local pipes: `<prefix>.capture`, `<prefix>.render`, and `<prefix>.control`. Control JSON is length-prefixed and uses version 2 kinds `hello`, `ready`, `device_lost`, `device_restored`, `stats`, `playback_started`, `playback_stopped`, `playback_cancel`, `shutdown`, and `error`.
- Native Agent signaling uses the reliable `evatar.audio.control` LiveKit data topic and the shared `native_signals.py` codec. The appliance accepts signals only from the configured Agent identity, or from an Agent-kind participant when no identity is configured, and only when `stream_epoch` matches the connected gateway epoch.
- JSON protocol epochs must be actual non-negative integers. Reject booleans explicitly because Python treats `bool` as an `int` subtype.
- Capture overflow drops the oldest frame and exposes a sequence gap. Render overflow or three consecutive active-playback underruns clears the playback, rejects more render frames, and requires a new `playback_started` event.
- Device recovery retries only the configured endpoint IDs, creates a new `stream_epoch`, clears all queues, and rebuilds WebRTC APM. A new Python pipe connection resets its epoch baseline because a restarted gateway process begins a new epoch domain.
- The pinned WebRTC revision uses `BuiltinAudioProcessingBuilder(config).Build(CreateEnvironment())`. Build the project-owned `complete_static_lib` GN overlay; linking the upstream `audio_processing.lib` alone omits transitive objects.
- Model workers expose OpenAI-compatible localhost APIs. Model SDK imports stay at adapter/runtime boundaries.
- Raw audio, tokens, API secrets, and complete transcripts are redacted from default logs.
- `AgentSession` is the only owner of VAD/STT/LLM/TTS orchestration, history, playback, interruption, and idle state. Event projection is synchronous and stateless, then published on `evatar.session.events` without raw audio or full transcripts.
- FAISS-capable installations load and validate `speakers.faiss` against the ordered user mapping and SQLite metadata, then use `Index.search` for matching. NumPy search is only the no-FAISS test/runtime fallback.

### 4. Validation & Error Matrix

- Wrong PCM size/rate/channels -> `AudioContractError` before IPC or persistence.
- Missing openWakeWord model -> setup error naming the exact download command; never download during a live session.
- Unknown wake mode -> fall back to configured mode, never bypass wake gating.
- Missing optional runtime dependency -> explicit 503 or `DependencyUnavailable`.
- Missing WebRTC APM build -> native gateway exits non-zero; passthrough is forbidden.
- Wrong pipe protocol/control version or frame dimensions -> disconnect; do not attempt compatibility fallback.
- Malformed native LiveKit signal, untrusted sender, or stale epoch -> ignore without changing wake or playback state.
- Missing configured endpoint -> `device_lost`/`degraded`, bounded retry against the same ID, and no default-device substitution.
- Render backpressure/continuous underrun -> clear current playback and propagate `playback_cancel` through Python to `AgentSession.interrupt(force=True)`.
- FAISS vector dimension mismatch -> reject registration without modifying the existing index.
- Non-finite speaker embeddings or FAISS/JSON/SQLite dimension/cardinality mismatch -> reject before search or startup; never silently rebuild from inconsistent metadata.

### 5. Good/Base/Bad Cases

- Good: token mode reaches participant attributes, RoomIO applies `WakeGateProcessor`, and only post-wake audio reaches VAD/STT.
- Good: native openWakeWord detects on locally resampled 16 kHz/80 ms PCM, then `appliance-audio` publishes processed 48 kHz frames and renders only the selected Agent track.
- Base: no registered voice match returns a session-scoped guest identity and conversation continues.
- Base: a fixed endpoint disappears, media stops, the same endpoint reconnects, and the first recovered frame has a new epoch/sequence domain.
- Bad: placing AEC3 inside the Agent without the device render reference, or logging full transcript/audio payloads.
- Bad: submitting a render reference before WASAPI grants the render buffer, silently following the Windows default endpoint, or treating idle silence as a playback underrun.

### 6. Tests Required

- Assert exact 10 ms audio framing and gateway encoding.
- Compile WASAPI and the C ABI wrapper with MSVC; CTest frame assembly, bounded queues, lifecycle backoff, real three-pipe round trips, and missing-APM fail-closed startup.
- With pinned APM, run `apm_fixture` for reverse/capture processing and require processing p95 below 5 ms plus the acoustic report thresholds.
- With local LiveKit, publish 10 ms native audio in a real room and assert a second participant receives a 960-byte frame.
- Assert both wake modes, silence-before-wake, idle sleep, and turn-close behavior.
- Assert token payload validation and registration create/add/complete/delete round trips.
- Assert speaker registration, threshold match, deletion, anonymous clustering, and session clear.
- Assert FAISS reload invokes `read_index`, matching invokes `Index.search`, and corrupt cardinality fails startup.
- Assert projected AgentSession events serialize to the versioned `evatar.session.events` contract without transcript or audio fields.
- Run Ruff, mypy, pytest, Vite build, Compose config, worker registration, and an RTC room join smoke test.

### 7. Wrong vs Correct

#### Wrong

```python
# Pretends AEC is active even though no render reference is available.
processed = microphone_pcm
```

#### Correct

```python
# The native device boundary owns both directions and refuses passthrough.
gateway.submit_render_reference(render_pcm)
processed = gateway.process_capture(microphone_pcm)
```

For the pinned WebRTC revision, do not use the removed legacy builder:

```cpp
// Wrong: legacy API and an incomplete transitive static library.
auto apm = webrtc::AudioProcessingBuilder().Create();
```

```cpp
// Correct: pinned API plus the project complete_static_lib GN overlay.
auto apm = webrtc::BuiltinAudioProcessingBuilder(config)
               .Build(webrtc::CreateEnvironment());
```

Do not wrap LiveKit Agents in a second conversation pipeline:

```python
# Wrong: a second executor owns turns and cancellation.
await custom_session.handle_turn(audio)

# Correct: extend the official contracts and let AgentSession own the turn.
session = AgentSession(vad=vad, stt=stt, llm=llm, tts=tts)
```
