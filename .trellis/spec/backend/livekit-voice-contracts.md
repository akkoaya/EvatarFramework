# EvatarFramework LiveKit And Provider Contracts

## Scenario: Remote Provider Voice Runtime

### 1. Scope / Trigger

Apply when changing provider storage, credentials, model-test APIs, LiveKit
composition, tokens, session events, browser/native audio, or deployment.
`AgentSession` remains the sole turn executor. Model processes are external.

### 2. Signatures

- `GET /api/providers/schema`, `GET|POST /api/providers`.
- `GET|PUT|DELETE /api/providers/{id}`.
- `PUT /api/providers/{id}/default`, `POST /api/providers/{id}/test`.
- `GET /api/capabilities`, `POST /api/tests/{asr,llm,tts}`.
- `POST /api/token` accepts `identity`,
  `disabled|continuous|wake_each_turn`, and an optional wake-word model ID; its
  response includes the collision-resistant browser room granted by the JWT.
- SQLite provider rows contain capability, adapter, name, URL, model, settings,
  encrypted secrets, enabled/default flags, and timestamps.
- Runtime commands are `python -m evatar_framework.runtime.agent dev` and
  `python -m uvicorn evatar_framework.runtime.web_app:app`.

### 3. Contracts

- Core imports no FastAPI, LiveKit, cryptography, model SDK, or native binary.
- Static code-owned adapter registration is the only source of form schemas;
  configuration never loads arbitrary Python modules.
- OpenAI ASR tests use compatible transcription endpoints. Local sherpa-onnx
  uploaded 16-bit PCM or Float32 WAV tests normalize to 16-bit PCM, downmix, and
  resample to the configured ASR rate before in-process recognition. Realtime ASR
  uses either the legacy framework WebSocket protocol v1 or the static
  `sherpa-onnx-streaming` adapter. LLM uses chat
  completions. TTS uses either audio speech or the static in-process
  `sherpa-melo-tts` adapter with the official local VITS ONNX files. The legacy
  `piper` adapter remains optional for rollback only.
- External voice adapters are optionally imported only by private runtime
  composition and diagnostics. Provider records never select Python modules.
- LiveKit plugin modules that self-register are preloaded by the Worker on its
  main thread before any job is accepted. Job threads create provider instances
  but must not perform a plugin's first import.
- Sherpa-onnx loads one streaming Zipformer transducer with CPU provider. The
  provider explicitly stores the sherpa `model_type` (`zipformer` by default;
  `zipformer2` for the current xlarge export) rather than inferring it from a
  model name. Changed non-empty hypotheses are interim; lightweight
  blank/silence endpoint detection
  marks the current hypothesis final and resets the stream. The adapter applies a
  configurable PCM RMS gate (default `0.01`) with a short voiced confirmation and
  pre-roll so idle microphone noise does not create a recognizer or transcript.
  When runtime VAD state is available, hypotheses and finals are discarded unless
  the current turn has entered Silero speaking state. LiveKit Silero remains
  authoritative for speaking state, turn handling, and interruption.
- MeloTTS loads the official `vits-melo-tts-zh_en` model, lexicon, tokens, and
  date/number/phone rule FSTs in the Agent Worker through sherpa-onnx's `cpu`
  provider. It is not started through an ASR, subprocess, container, HTTP
  service, or a second playback queue.
- MeloTTS synthesis runs off the AgentSession event loop. VITS is offline, so
  AgentSession sentence segmentation defines the streaming boundary. Stream
  cancellation prevents completed stale PCM from being emitted, and the model
  sample rate is the source of truth for playback.
- Streamed LLM text is sanitized before speech segmentation: reasoning blocks,
  Markdown markers, and smart/full-width punctuation that is outside the
  configured MeloTTS lexicon are normalized without adding text to history.
- At most one default exists per capability. Disabling/deleting a default
  leaves the capability unconfigured and never picks a replacement.
- AES-GCM envelopes are bound to provider ID. Public DTOs expose only masked
  state; `[__HIDDEN__]` retains an existing credential.
- Agent jobs resolve three enabled defaults before creating `AgentSession`.
- Every browser token uses a new collision-resistant room derived from the
  configured room prefix. The JWT room grant and response room must match. A
  fixed browser room is forbidden because a surviving room can outlive its
  Agent job, and a later join does not guarantee that LiveKit redispatches one.
- Disabled wake mode bypasses wake-word model loading and passes browser audio
  directly to LiveKit VAD/STT. Active wake modes resolve the per-session model
  ID from signed participant attributes, falling back to server configuration.
- The framework never starts or supervises model services. Sherpa-onnx STT and
  MeloTTS are loaded in-process from explicitly configured local files.
- Session events remain versioned and use reliable topic
  `evatar.framework.session.events` by default.
- Browser controls use a separate reliable topic
  `evatar.framework.session.control` by default. Version-1 commands are
  `interrupt`, `text`, and `end`; the AgentSession remains the only executor.
- Browser token responses include the configured session control topic so a
  client never guesses a deployment-specific topic.
- LiveKit Server is pinned to `v1.13.4` with Python RTC `1.1.x`, Agents
  `1.6.x`, and browser client `2.15.x`. Turn handling uses the LiveKit 1.6
  typed-dict contract: local VAD turn detection with dynamic endpointing
  (`0.3`/`2.0`, alpha `0.9`),
  VAD interruption (`0.3` seconds, zero word threshold), one-second false
  interruption recovery, preemptive LLM, and non-preemptive TTS.
- Session event schema v1 additively supports `transcript_partial`,
  `transcript_final`, and `stage_failed`; transcript payloads carry an additive
  `role` (`user` or `assistant`), partial transcripts are projections only and
  never become conversation history. Assistant partials are cumulative LLM
  stream projections. The first assistant partial is published before its LLM
  chunk is handed to TTS, so the browser can render the answer before playback;
  later partials remain asynchronous. The final assistant entry comes from the
  AgentSession `conversation_item_added` callback and closes the replaceable
  draft.
- `GET /api/voice/health` concurrently reports LiveKit, Agent Worker, ASR,
  LLM, and TTS as `ready`, `degraded`, or `unavailable`. Worker status is based
  on the Agent heartbeat rather than browser publication state.
- Voice telemetry is best-effort JSONL under the configured data directory and
  excludes audio and transcript content.
- LiveKit SDK metrics are projected as framework-owned `pipeline_metric` events.
  Payloads use milliseconds and stable component names (`eou`, `asr`, `llm`,
  `tts`); SDK metric classes never cross the session event boundary. Streaming
  ASR `first_response_ms` is measured from `speech_started` to the first
  non-empty interim or final transcript because LiveKit `STTMetrics` has no
  native TTFB field.

### 4. Validation & Error Matrix

- Invalid URL scheme/adapter capability -> validation error before persistence.
- Missing or disabled default -> explicit startup failure before session start.
- LiveKit plugin unavailable at Worker startup -> explicit runtime dependency
  failure; never defer first import to a job thread where registration fails.
- Wrong key/tampered envelope -> decryption failure; never generate a fallback.
- Redirect, timeout, oversized or malformed provider response -> structured
  provider error without credentials.
- Missing `EvatarFramework-plugins` -> `dependency_unavailable` with the
  install command; a missing transitive plugin dependency -> distinct reinstall
  guidance rather than pretending the plugin package itself is absent.
- Missing sherpa model file/dependency, malformed PCM, or recognizer failure ->
  non-retryable provider failure before or during the Agent job.
- Missing MeloTTS model assets, invalid synthesis settings, empty audio, or an
  unexpected audio format -> non-retryable provider failure. The same matrix
  applies to the optional legacy Piper adapter.
- Invalid event version/topic/payload -> ignore or raise at the owning boundary.
- Missing native endpoint/APM -> fail closed; never select a default device or
  pass unprocessed native audio.

### 5. Good/Base/Bad Cases

- Good: a new job resolves stored remote providers and creates one AgentSession.
- Good: the Worker registers LiveKit plugins on its main thread, then dispatched
  jobs reuse those modules and remain connected for the room lifetime.
- Good: two browser token requests receive distinct rooms, and each response
  room is identical to the room in that token's LiveKit grant.
- Good: provider edits preserve hidden secrets and apply to future jobs.
- Good: vendor adapter IDs resolve inside private composition and return only
  framework-owned diagnostic DTOs at the API boundary.
- Good: one AgentSession reuses a MeloTTS VITS instance while sentence chunks
  synthesize off-loop and cancelled chunks never reach playback.
- Base: an unset secret remains unconfigured and is never serialized as a mask.
- Base: OpenAI and legacy `remote-streaming-asr` providers remain valid when
  the optional plugin package is not installed.
- Bad: starting `uvicorn evatar_framework.workers.*` from this repository.
- Bad: importing a Python provider module named in database configuration.
- Bad: adding a second conversation state machine around AgentSession.
- Bad: wrapping sherpa-onnx, MeloTTS, or Piper in a framework-owned model service.

### 6. Tests Required

- Assert CRUD/default transaction invariants and URL/schema validation.
- Assert key lifecycle, tamper/wrong-key failure, masking, hidden sentinel, and
  cache expiration.
- Mock provider success, timeout, redirect, malformed, oversized, and error
  responses; assert no credential disclosure.
- Assert Agent default resolution and exactly one AgentSession construction.
- Assert the Worker preload path imports the explicit LiveKit OpenAI plugin.
- Assert consecutive browser token requests use distinct rooms and each JWT
  room claim equals the room returned by the API.
- Assert sherpa local path validation, CPU recognizer construction, interim/final
  mapping, uploaded WAV conversion, malformed PCM, cancellation, and bounded
  stream flow.
- Assert STT, LLM, TTS, and end-of-utterance metrics map to framework event
  fields, and unsupported SDK metrics are ignored.
- Assert MeloTTS local asset validation, CPU-only VITS loading, configured sample
  rate, PCM emission, empty/malformed output handling, and cancellation. Keep
  equivalent coverage for the optional Piper rollback adapter.
- Assert top-level framework imports load neither LiveKit nor
  `evatar_framework_plugins`; schema/REST responses contain no LiveKit types.
- Run Ruff, strict mypy, pytest, compileall, import isolation, frontend checks,
  Compose validation, and browser desktop/mobile verification.

### 7. Wrong vs Correct

#### Wrong

```python
await subprocess.create_subprocess_exec("python", "model_server.py")
```

#### Correct

```python
stt, llm, tts = resolve_livekit_providers(provider_service)
session = AgentSession(vad=vad, stt=stt, llm=llm, tts=tts)
```
