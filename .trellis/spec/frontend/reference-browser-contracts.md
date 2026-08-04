# Operations Console Contracts

## Scenario: Local Provider And Voice Console

### 1. Scope / Trigger

Apply when changing `examples/browser-voice-client`, provider/model-test DTOs,
audio diagnostics, token/session behavior, or responsive console layout. This
is a product-neutral localhost operations tool.

### 2. Signatures

- Routes: `/overview`, `/providers`, `/audio`, `/models`, `/session`.
- Token request: `POST /api/token` with `identity`, `wake_mode`, and an optional
  wake-word model ID; response includes the unique browser `room` and
  `session_event_topic`.
- The same token response includes `session_control_topic`; clients publish
  version-1 `interrupt` and `text` commands there for AgentSession controls.
- Provider forms consume `GET /api/providers/schema` field definitions.
- Secret edit value `[__HIDDEN__]` means retain the configured value.
- Supported session display states: idle, connecting, listening, thinking,
  speaking, interrupted, and error.

### 3. Contracts

- React Router owns views; TanStack Query owns server state and invalidation.
- Provider fields are schema-driven. React must not hard-code vendor fields.
- The browser calls only the framework API and never sends credentials directly
  to an external provider.
- Publish exactly one LiveKit microphone track with AEC, NS, AGC, and mono.
- Microphone publication does not prove pipeline readiness. Keep the session in
  `connecting` with a waiting-for-Agent detail until an `agent-*` remote
  participant is present; only then transition to `listening`.
- Bound the Agent wait. On timeout, stop the microphone, disconnect the room,
  and show actionable worker-start guidance instead of silent empty metrics.
- Attach subscribed audio, apply `setSinkId` when available, and detach on
  unsubscribe/disconnect.
- Decode only version-1 events on the response-provided topic.
- Consume `/api/voice/health` for provider readiness; local microphone and room
  state must never be projected as provider readiness.
- Render `transcript_partial` as replaceable display-only text and append only
  `transcript_final` entries. Treat retryable `stage_failed` events as visible,
  recoverable listening state rather than disconnecting the room.
- The session view may show a local microphone level from the already-published
  track for diagnostics, but only backend `speech_started`/`speech_ended` events
  determine whether VAD detected a turn. Chat history renders final user and
  assistant transcript entries; user and assistant partial text remains
  replaceable draft content until its corresponding final event.
- Session diagnostics consume framework `pipeline_metric` events and display
  end-of-utterance, ASR, LLM, TTS, and speech-end-to-playback latency in
  milliseconds. React never inspects LiveKit SDK metric types.
- MediaRecorder, MediaStream tracks, AudioContext, animation frames, audio
  elements, abort controllers, and object URLs are cleaned up on replacement or
  unmount.

### 4. Validation & Error Matrix

- Token non-2xx/capture denial -> clean partial room state and restore controls.
- Agent absent after the bounded readiness timeout -> clean microphone and room
  state, then show an actionable Agent Worker error.
- Schema/list failure -> show error; do not invent an adapter form.
- No enabled test provider -> empty state and disabled execution.
- Invalid/unrelated event -> ignore without changing display state.
- Unsupported output routing -> keep browser default output.
- Disconnect -> stop local track, remove audio, and return idle.

### 5. Good/Base/Bad Cases

- Good: masked provider edit retains its credential and invalidates queries.
- Good: recording and model tests expose loading/result/error/cancel states.
- Good: reconnect moves connecting -> listening and cleanup is idempotent.
- Good: microphone publication shows that the client is waiting for Agent; an
  `agent-*` participant then moves the session to listening.
- Base: `setSinkId` is absent and playback uses the default speaker.
- Bad: provider-specific fields or external credential fetches in React.
- Bad: avatar, persona, character assets, or product navigation in the console.

### 6. Tests Required

- Assert exact `livekit-client` pin and AEC/NS/AGC capture constraints.
- Assert one microphone publication, topic decoder, reconnect, interruption,
  Agent readiness/timeout behavior, remote audio routing fallback, and cleanup.
- Assert pipeline metric decoding, invalid component rejection, and bounded
  speech-end-to-playback calculations from framework event timestamps.
- Assert microphone level cleanup and bounded level mapping, VAD event projection,
  and user/assistant chat message ordering.
- Assert schema fields, secret masking, empty/error/result states, request
  cancellation, recording cleanup, and object URL revocation.
- Run typecheck, unit tests, production build, and desktop/mobile browser checks
  without blank rendering or overlap.

### 7. Wrong vs Correct

#### Wrong

```ts
fetch(provider.base_url, { headers: { Authorization: apiKey } })
```

#### Correct

```ts
api.testProvider(provider.id)
```
