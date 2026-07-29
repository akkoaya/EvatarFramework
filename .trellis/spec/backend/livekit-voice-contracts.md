# EvatarFramework LiveKit Voice Contracts

## Scenario: Framework Voice Runtime

### 1. Scope / Trigger

Apply this spec when changing public package exports, LiveKit session
composition, browser tokens, audio frames, session events, model providers,
wake gating, speaker persistence, configuration, or the native endpoint
adapter. These contracts cross SDK, Agent, workers, LiveKit, browser, native
audio, and deployment layers.

EvatarFramework is a reusable framework. Product UI, digital-human rendering,
character assets, persona, and business policy belong to downstream
applications. LiveKit Agents AgentSession remains the sole turn executor.

### 2. Signatures

- Distribution: evatar-framework; import package: evatar_framework.
- Stable core imports are explicitly exported by evatar_framework.__all__.
- POST /api/token accepts identity: str and
  wake_mode: continuous | wake_each_turn.
- AudioFrame is 48 kHz mono PCM16 with exactly 960 bytes per 10 ms frame,
  integer timestamp_ns, sequence, and stream_epoch.
- Model extensions implement livekit.agents STT, TTS, or LLM contracts, or use
  an official LiveKit plugin. Do not add a parallel model/session protocol.
- Reference commands:
  - python -m evatar_framework.runtime.agent dev
  - python -m uvicorn evatar_framework.runtime.web_app:app
  - python -m evatar_framework.tooling.prepare_models
  - python -m evatar_framework.integrations.native_audio.client
- Session events use reliable topic evatar.framework.session.events by default.
- Native Agent signals use reliable topic evatar.framework.audio.control by
  default.
- Native audio protocol v3 uses a 48-byte EVAF header plus 960 PCM bytes.
- Native pipes default to evatar.framework.audio.capture,
  evatar.framework.audio.render, and evatar.framework.audio.control.
- Native C++ namespace is evatar_framework::audio; C ABI symbols begin with
  evatar_framework_apm_; WebRTC build option is
  EVATAR_FRAMEWORK_WITH_WEBRTC.
- SpeakerStore.register, match, and delete own FAISS/metadata consistency.

### 3. Contracts

- Core imports only standard-library and lightweight declared core
  dependencies. Importing evatar_framework must not import LiveKit, FastAPI,
  PyTorch, FAISS, sherpa-onnx, CosyVoice, CUDA, or native binaries.
- Dependency direction is core <- providers/integrations <- runtime/workers.
  Core never imports runtime, workers, examples, deployment, or native code.
- All settings use EVATAR_FRAMEWORK_. No old-prefix lookup or compatibility
  alias is allowed.
- AgentSession owns VAD/STT/LLM/TTS orchestration, history, playback,
  interruption, and idle state. Event projection is synchronous and stateless.
- Session events are immutable, versioned, standalone-decodable, and omit raw
  audio and full transcripts by default.
- Browser token attributes contain wake_mode and client=browser. The token API
  response also exposes session_event_topic so an external client follows a
  configured topic. Unknown wake modes fall back to validated settings.
- Browser audio enables Chromium echoCancellation, noiseSuppression, and
  autoGainControl. Agent input AGC is disabled for already-processed browser
  and native audio.
- Reference providers are replaceable. Heavy SDK imports stay at provider,
  worker, integration, or runtime boundaries.
- Prepared model artifacts require runtime-lock.json with artifact hashes and
  the checked-in manifest hash before workers start.
- Native protocol v3 control JSON contains version, kind, stream_epoch, and
  payload. Epochs are actual non-negative integers; bool is rejected.
- Native Gateway uses fixed endpoint IDs, submits actual rendered frames to
  APM reverse processing, and processes capture through AEC3/NS/AGC2.
- Native Gateway fails closed without the pinned complete WebRTC APM static
  library. It never silently passes audio through or follows default devices.
- Raw audio, secrets, tokens, and full transcripts are redacted from default
  logs.
- The browser client under examples/browser-voice-client is a reference
  consumer, not a product frontend.

### 4. Validation & Error Matrix

- Wrong PCM size/rate/channels -> AudioContractError before IPC or persistence.
- Optional dependency unavailable -> structured DependencyUnavailable or HTTP
  503 at the owning boundary.
- Unknown event version or invalid payload -> EventContractError.
- Wrong native frame/control version -> disconnect; no compatibility fallback.
- Native bool/negative epoch -> AudioContractError.
- Missing configured endpoint -> degraded state and bounded retry of the same
  endpoint ID; never substitute a default device.
- Missing WebRTC APM build -> native gateway exits non-zero.
- Capture overflow -> drop oldest and expose a sequence gap.
- Render overflow or sustained underrun -> clear current playback, reject stale
  frames, and propagate playback_cancel to AgentSession interruption.
- Missing wake model -> setup error with explicit preparation command; never
  download during a live session.
- Empty or manifest-detached runtime model lock -> startup failure.
- FAISS dimension/cardinality/non-finite mismatch -> reject without modifying
  the existing index.
- Docker LiveKit advertises a private 172.x candidate to localhost Chrome ->
  restore the published node IP; do not work around it in browser code.

### 5. Good/Base/Bad Cases

- Good: importing evatar_framework exposes core contracts without importing
  optional runtime modules.
- Good: one AgentSession composes official LiveKit contracts and publishes
  projection events on the configured framework topic.
- Good: a standalone downstream consumer decodes session events without
  importing the runnable Agent service.
- Good: Chrome publishes one processed microphone track and receives Agent
  audio with Barge-in.
- Good: native APM receives render reference before capture processing and
  recovered devices start a new epoch/sequence domain.
- Base: no registered speaker match returns a session-scoped guest identity and
  conversation continues.
- Bad: introducing an application turn state machine around AgentSession.
- Bad: importing model SDKs from core or re-exporting workers from the top-level
  package.
- Bad: adding product persona, avatar state, or rendering policy to core.
- Bad: accepting v2 native messages or legacy EVATAR_ settings.
- Bad: running Agent-side AEC without the endpoint render reference.

### 6. Tests Required

- Assert top-level public API and optional-dependency import isolation.
- Assert exact 10 ms AudioFrame validation and native protocol v3 round trips.
- Assert control and LiveKit native-signal v3 reject wrong versions, bool
  epochs, and malformed payloads.
- Assert both wake modes, silence-before-wake, idle sleep, and turn close.
- Assert session event codec, privacy fields, configurable topic, and
  standalone decoding.
- Assert only one AgentSession construction owns the reference runtime.
- Assert token validation, registration API, speaker register/match/delete,
  anonymous clustering, and FAISS corruption handling.
- Run Ruff, strict mypy, pytest, compileall, Vite build, and Compose config.
- Compile Native Gateway with MSVC and CTest protocol, pipe, queue, lifecycle,
  and missing-APM fail-closed behavior.
- With the pinned APM, run the acoustic fixture and target-hardware qualification.
- With local LiveKit explicitly enabled, verify native/browser publication,
  Agent subscription, playback, and Barge-in.

### 7. Wrong vs Correct

#### Wrong

~~~python
from evatar_framework.core import model_worker

await custom_turn_executor.handle(audio)
~~~

#### Correct

~~~python
from evatar_framework import AudioFrame, decode_session_event

session = AgentSession(vad=vad, stt=stt, llm=llm, tts=tts)
event = decode_session_event(payload)
~~~

#### Wrong

~~~cpp
namespace evatar::audio {
// Legacy protocol v2 implementation.
}
~~~

#### Correct

~~~cpp
namespace evatar_framework::audio {
inline constexpr std::uint16_t kProtocolVersion = 3;
}
~~~
