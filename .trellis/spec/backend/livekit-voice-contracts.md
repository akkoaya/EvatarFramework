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
- OpenAI ASR tests use compatible transcription endpoints; `funasr-streaming`
  connection and uploaded 16-bit PCM or Float32 WAV tests perform a bounded
  official WebSocket start/audio/end exchange in the provider diagnostic
  boundary. Uploaded WAV audio is normalized to 16-bit PCM, downmixed, and
  resampled to the configured ASR rate. Realtime ASR
  uses either the legacy framework
  WebSocket protocol v1 or the static `funasr-streaming` adapter. LLM uses chat
  completions. TTS uses either audio speech or the static `cosyvoice2` adapter
  for official CosyVoice2 `/inference_*` endpoints.
- External voice adapters are optionally imported only by private runtime
  composition and diagnostics. Provider records never select Python modules.
- LiveKit plugin modules that self-register are preloaded by the Worker on its
  main thread before any job is accepted. Job threads create provider instances
  but must not perform a plugin's first import.
- FunASR `online` and `2pass-online` results are interim; `offline`,
  `2pass-offline`, and terminal results are final. In particular,
  `2pass-online` remains interim even when an upstream payload sets
  `is_final=true`, because its offline correction is still pending.
- Both FunASR diagnostics and realtime adapters request the official `binary`
  WebSocket subprotocol. Omitting it can make the server reject the handshake
  with HTTP 400 before any start or audio payload is sent.
- FunASR WebSocket binary audio declared as `wav_format=pcm` is PCM16LE owned by
  the protocol boundary. The receiving service must decode it directly and
  must not pass it through container sniffing: arbitrary PCM samples can
  resemble valid MPEG frame headers and trigger a false MP3 decode.
- CosyVoice2 prompt audio must be an explicit HTTP(S) URL. Prompt and output
  streams are bounded, redirects are rejected, and local file paths are not a
  supported configuration contract.
- CosyVoice2 zero-shot services may cache prompt features by prompt text and
  audio content. The cache must be bounded, eviction must remove the matching
  entry from the model's speaker-feature store, and temporary prompt files must
  be removed after completion, cancellation, or setup failure.
- A CosyVoice2 streaming request may grow its token hop length locally while
  producing later chunks, but it must not write that value back to the shared
  model. Mutating the model-level hop length makes later requests wait for up
  to the previous request's final hop size and regresses first-audio latency.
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
- The framework never starts, supervises, downloads, packages, or health-manages
  ASR, LLM, or TTS model processes.
- Session events remain versioned and use reliable topic
  `evatar.framework.session.events` by default.
- LiveKit SDK metrics are projected as framework-owned `pipeline_metric` events.
  Payloads use milliseconds and stable component names (`eou`, `asr`, `llm`,
  `tts`); SDK metric classes never cross the session event boundary.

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
- FunASR socket closure before a final transcript -> connection failure; never
  wait indefinitely for more audio or promote `2pass-online` to final.
- FunASR HTTP 400 during WebSocket upgrade -> verify the `binary` subprotocol
  is present before investigating start-message or audio payload fields.
- CosyVoice2 prompt/output over configured byte limits, odd-length PCM, or
  redirect -> non-retryable provider failure; timeout and 5xx preserve
  retryability and upstream status where available.
- CosyVoice2 prompt feature extraction failure -> propagate the provider error
  and remove the request's temporary prompt file without caching a partial
  speaker entry.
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
- Good: repeated zero-shot requests reuse bounded prompt features while each
  streaming request starts from the model's configured base token hop length.
- Base: an unset secret remains unconfigured and is never serialized as a mask.
- Base: OpenAI and legacy `remote-streaming-asr` providers remain valid when
  the optional plugin package is not installed.
- Bad: starting `uvicorn evatar_framework.workers.*` from this repository.
- Bad: importing a Python provider module named in database configuration.
- Bad: adding a second conversation state machine around AgentSession.
- Bad: increasing `self.token_hop_len` inside one synthesis request, because
  the mutated value becomes the first-chunk threshold for every later request.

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
- Assert official FunASR start/audio/end payloads, interim/offline-correction
  mapping, `binary` WebSocket subprotocol, uploaded WAV conversion, connectivity
  probe acknowledgement, early disconnect, timeout, cancellation, and
  finite-buffer flow. Include PCM16 payloads whose leading samples resemble
  MPEG frame headers and verify VAD/ASR receive a waveform without invoking a
  container decoder.
- Assert STT, LLM, TTS, and end-of-utterance metrics map to framework event
  fields, and unsupported SDK metrics are ignored.
- Assert every CosyVoice2 mode payload, prompt/output bounds, PCM chunk
  alignment, redirects, status/retryability mapping, timeout, and cancellation.
- Assert repeated CosyVoice2 streaming requests leave the model-level token hop
  unchanged; zero-shot cache hits skip prompt extraction, bounded eviction
  removes model speaker features, and setup failures remove temporary files.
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
