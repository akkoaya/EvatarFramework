# Technical design

## Architecture boundary

The framework keeps one LiveKit `AgentSession` per dispatched room. LiveKit
`RoomIO` owns media transport; WakeGate, VAD/turn detection, STT, LLM, and TTS
remain replaceable nodes. Event projection and telemetry observe this pipeline
but do not create a second conversation queue or state machine.

## Data flow

1. Browser publishes an Opus/RED microphone track to a unique LiveKit room.
2. RoomIO supplies 16 kHz mono frames. WakeGate passes frames directly when
   wake-up is disabled and gates them through OpenWakeWord otherwise.
3. Silero VAD plus the local turn detector establish speech boundaries. One
   in-process sherpa-onnx streaming Zipformer emits interim and final text;
   only final text reaches conversation
   history and the LLM.
4. The OpenAI-compatible LiveKit LLM node streams Ollama tokens. A speech text
   filter removes reasoning and non-spoken Markdown before sentence-level TTS
   segmentation.
5. sherpa-onnx MeloTTS runs locally through its CPU VITS runtime. The LiveKit
   adapter accepts sentence chunks, emits 44100 Hz mono PCM frames, and closes
   synthesis promptly on AgentSession interruption. It follows the plugin
   boundary used by CoreWorxLab/local-livekit-plugins without introducing a
   second playback queue. The optional legacy Piper adapter is not the default.

## Contracts

### Turn handling

Centralize defaults in a typed configuration/factory so runtime and tests share
the same values. Use local turn detection with `min_endpointing_delay=0.3`,
`max_endpointing_delay=2.0`, `min_interruption_duration=0.3`,
`false_interruption_timeout=1.0`, preemptive generation enabled, and a
language-independent interruption word threshold.

### Session event v1

Keep the existing envelope and topic. Add event kinds for
`transcript_partial`, `transcript_final`, and `stage_failed`; add
`correlation_id` to stage events. New payload fields are optional so old clients
continue to parse v1. Interim events are display-only.

### Health API

`GET /api/voice/health` returns an aggregate status and a component map. Each
component includes status, latency in milliseconds when probed, checked-at time,
and an optional stable error code/message. Probes are bounded and concurrent;
the endpoint never starts a service. Worker readiness uses authoritative
LiveKit/dispatch state where available rather than browser connection state.

### Error recovery

Provider timeouts and retryable 5xx errors get one bounded retry at the provider
boundary. Final failure emits `stage_failed` with stage, error code,
retryability, and correlation ID, records telemetry, and returns to listening.
Protocol, configuration, and non-retryable errors are not retried.

### Telemetry

Use a single session observer to write sanitized JSONL records and optional OTel
spans. Records contain identifiers, stage, duration, outcome, retry/cancellation
flags, and timestamps, but no audio or transcript body. Writes must not block
the audio pipeline and failure to write telemetry must not fail a session.

## Compatibility and rollout

- First pin LiveKit v1.13.4 and validate the existing event transport.
- Ship additive backend event/health contracts before updating the browser.
- Keep unknown event kinds ignorable in the browser.
- MeloTTS is the primary replacement: remove CosyVoice2/3 schemas and runtime
  branches. Keep Piper only as an explicitly selected rollback provider until
  MeloTTS acceptance is complete.
- Sherpa STT is also a deliberate replacement: validate the INT8 streaming model
  before deleting FunASR, then remove the FunASR compatibility path and runtime.
- Feature behavior is configured with conservative defaults and may be disabled
  independently if a deployed LiveKit Agents minor version lacks an option.

## Rollback

- Revert the LiveKit image pin independently if deployment compatibility fails.
- New event kinds and health fields are additive and can remain unused by older
  clients.
- Telemetry and health probes must be removable without changing AgentSession
  media behavior.
- Turn settings are centralized so defaults can be rolled back in one place.

## Risks

- LiveKit APIs differ across the pinned Python package versions; signature
  inspection and compatibility tests are required before setting turn options.
- Worker readiness may require a LiveKit API query unavailable in local/offline
  mode; that state must be `degraded`, not falsely `ready`.
- TTS buffering can improve continuity while increasing interruption tail; the
  buffer must remain bounded and validated against the 300 ms target.
