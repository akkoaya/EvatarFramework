# Technical Design

## Architecture

```text
React operations console
        |
        v
FastAPI localhost API
        |
        +--> ProviderService --> ProviderStore (SQLite)
        |          |                  |
        |          |                  +--> encrypted credential envelopes
        |          v
        |      SecretStore --> AES-GCM local backend
        |
        +--> Provider test adapters --> external ASR / LLM / TTS URLs
        |
        +--> LiveKit token/status APIs

LiveKit Agent job --> ProviderService defaults --> LiveKit STT / LLM / TTS adapters
```

The console and Agent share provider contracts and storage, but only the backend accesses decrypted
credentials. LiveKit `AgentSession` continues to own conversation execution.

## Backend Modules

- `providers/contracts.py`: capability, adapter kind, field schema, provider instance, masked secret,
  test metrics, and structured provider error contracts.
- `providers/registry.py`: static framework-owned adapter definitions and presets. This is the only
  source of supported dynamic form fields.
- `providers/store.py`: SQLite schema, transactions, instance CRUD, and default invariants.
- `providers/secrets.py`: `SecretStore`, versioned AES-GCM envelope, master-key provider, hidden
  sentinel handling, masking, and bounded TTL cache.
- `providers/adapters/`: protocol clients for OpenAI-compatible chat, speech, transcription, and the
  streaming ASR WebSocket contract.
- `integrations/livekit/providers.py`: resolves stored instances into LiveKit Agents contracts.
- `runtime/provider_api.py`: request/response schemas and provider/model-test routes composed into the
  existing FastAPI application.

Core top-level imports remain lightweight and do not import HTTP clients, FastAPI, LiveKit, or
cryptography. Provider/runtime modules own optional dependencies.

## Provider Data Model

Static adapter definitions contain:

- stable adapter ID and capability;
- localized label key and optional preset defaults;
- typed fields (`text`, `url`, `number`, `select`, `secret`);
- required/optional rules and safe defaults;
- supported test and streaming features.

SQLite `provider_instances` contains:

- UUID, capability, adapter ID, display name;
- base URL, model ID, settings JSON;
- encrypted secret JSON envelope;
- enabled/default booleans;
- created/updated timestamps.

A partial unique index enforces one default row per capability. Service transactions clear the old
default and set the new one atomically. Deleting/disabling a default leaves the capability explicitly
unconfigured.

## Credential Design

`cryptography.hazmat.primitives.ciphers.aead.AESGCM` encrypts canonical secret JSON. Envelopes contain
version, nonce, and ciphertext. Additional authenticated data binds ciphertext to the provider
instance ID and schema version.

Master-key order:

1. Validate `EVATAR_FRAMEWORK_SECRET_KEY` when set.
2. Otherwise load `data/secrets/master.key`.
3. If absent, generate 32 random bytes, write atomically, and restrict permissions where supported.
4. Never regenerate after an invalid/unreadable existing key.

Read APIs return `configured` and a fixed mask only. On update, `[__HIDDEN__]` retains the encrypted
value; empty explicitly clears it where allowed. Decrypted dictionaries live only in a size-bounded
TTL cache and are never logged.

`SecretStore` is protocol-based so Vault or cloud implementations can replace envelope persistence
later. External middleware is not part of the default startup path.

## HTTP API

- `GET /api/providers/schema`
- `GET /api/providers`
- `POST /api/providers`
- `GET /api/providers/{id}`
- `PUT /api/providers/{id}`
- `DELETE /api/providers/{id}`
- `PUT /api/providers/{id}/default`
- `POST /api/providers/{id}/test`
- `GET /api/capabilities`
- `POST /api/tests/asr` (multipart audio)
- `POST /api/tests/llm` (streamed NDJSON or SSE events)
- `POST /api/tests/tts` (audio body plus timing/format headers)
- existing token, config, health, and user/speaker APIs remain unless separately deprecated.

All outbound requests accept only `http`, `https`, `ws`, or `wss` as appropriate, use configured
short timeouts, disable redirects, cap response size, and translate failures into structured error
codes. Custom localhost/private URLs are permitted because the console is explicitly a trusted local
operator tool.

## Runtime Resolution

Each Agent job reads current enabled defaults before session creation:

- LLM and TTS use official LiveKit OpenAI-compatible adapters with stored base URL/model/credentials.
- Realtime ASR generalizes the current model-specific WebSocket adapter into a protocol-named remote
  STT adapter.
- Missing defaults, disabled providers, decryption failures, or incompatible adapters abort the job
  with structured logging and a projected framework error.

Configuration changes apply to new Agent jobs. Hot-swapping providers inside an active
`AgentSession` is out of scope.

## Frontend

Replace the example client with React + TypeScript while preserving its product-neutral location and
LiveKit contracts.

- App shell: compact sidebar, service status header, constrained workspace, responsive drawer on
  mobile.
- Overview: service/capability table, defaults, last test result, direct actions.
- Providers: capability tabs, dense instance table, schema-driven create/edit dialog, secret masking,
  enable/default/test commands.
- Audio Lab: stable device controls, level meter/canvas waveform, record timer, playback transport,
  sink selection, metadata.
- Model Lab: ASR, LLM, and TTS tabs with provider selector, capability-specific inputs, cancellable
  runs, output/timing/error panels.
- Session Test: existing wake mode/device/session controls and projected Agent state in the new shell.

TanStack Query owns server state and invalidation. Direct `fetch` streaming owns LLM event parsing.
Web Audio and MediaRecorder own diagnostics; LiveKit owns session media. Test media is held in memory
and object URLs are revoked on replacement/unmount.

## Deployment Migration

- Remove Python workers and local model-engine implementations.
- Remove model preparation/manifest tooling and tracked manifest.
- Remove `asr-worker` and `models` extras and heavy provider dependencies from the supported runtime.
- Remove ASR/CosyVoice Dockerfiles and model-check/asr/tts/llm Compose services.
- Simplify the application image to build the React console and install runtime dependencies.
- Keep LiveKit, Agent, and Web services; both use the shared data volume and secret key configuration.
- Preserve ignored local model/third-party directories without reading or deleting them.

## Rollback

The task is intentionally breaking but remains reversible through Git. Provider SQLite files use a
new filename and do not mutate existing user/speaker databases. No ignored model artifacts are
deleted, so a prior revision can still use them after rollback.
