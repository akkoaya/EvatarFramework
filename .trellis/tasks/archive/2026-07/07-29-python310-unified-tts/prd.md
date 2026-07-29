# Remote provider integrations and console redesign

## Goal

Refocus EvatarFramework on stable provider contracts, URL-based ASR/LLM/TTS integration, LiveKit
session composition, and a localhost operations console. External systems own model processes,
downloads, accelerators, and deployment lifecycles.

## Background

- The current repository packages Paraformer and CosyVoice workers, model preparation and locking,
  model-specific Docker images, and a vLLM service. This makes the framework responsible for model
  deployment instead of consuming provider capabilities.
- The current browser example is a status-only voice terminal without provider management,
  capability health, isolated model tests, or audio diagnostics.
- `xinnan-tech/xiaozhi-esp32-server` demonstrates useful separation among provider definitions,
  model instances, selected capability defaults, dynamic configuration fields, and management
  views. Its users, devices, OTA, knowledge bases, roles, and product control plane are not framework
  responsibilities.
- Dify demonstrates useful credential contracts: schema-marked secret fields, encrypted persistence,
  masked API responses, hidden sentinels for unchanged form values, and backend-only decryption.
  Its tenant RSA, RBAC, billing, plugin marketplace, object storage, Redis, and load-balancing stack
  are unnecessary for this localhost milestone.

## Requirements

### Framework Boundary

- EvatarFramework must not start, supervise, download, package, or health-manage ASR, LLM, or TTS
  model processes.
- LiveKit `AgentSession` remains the sole turn/session orchestrator.
- The runtime consumes enabled, selected remote provider instances through supported adapters.
- ASR, LLM, and TTS are replaceable capabilities. Each stored instance has an adapter kind, display
  name, endpoint URL, model identifier, non-secret settings, encrypted credentials, enabled state,
  and capability-specific default state.
- Exactly one enabled default may exist per capability. Disabling or deleting a default must not
  silently select an arbitrary replacement.

### Provider Protocols

- LLM uses OpenAI-compatible Chat Completions with streaming support.
- TTS uses OpenAI-compatible `/v1/audio/speech`.
- Isolated ASR tests use OpenAI-compatible `/v1/audio/transcriptions`.
- Realtime Agent ASR uses the framework's versioned streaming WebSocket contract.
- Presets for OpenAI-compatible, custom URL, and local endpoints resolve to the same protocol
  adapters. Vendor-specific protocols are future code-registered adapters.
- Configuration must never load or execute an arbitrary Python module.

### Credentials And Persistence

- The first milestone is localhost-only and single-operator. The web service binds to loopback by
  default and has no login, roles, or remote multi-user access.
- Provider/model metadata and encrypted credential envelopes are stored in SQLite.
- Secret fields are encrypted with authenticated AES-GCM before persistence. The application master
  key comes from `EVATAR_FRAMEWORK_SECRET_KEY` or a separately generated, permission-restricted
  local key file.
- Public APIs return only masked/configured secret metadata. An explicit hidden sentinel preserves
  an unchanged secret during edits. The browser never sends provider credentials directly to a
  third-party service.
- Decryption happens only at provider invocation/validation boundaries. A bounded in-process TTL
  cache is allowed; Redis is not required.
- A framework-owned `SecretStore` interface permits future Vault, cloud secret-manager,
  operating-system keyring, or external-cache adapters without changing provider records or APIs.

### Operations Console

- Replace the vanilla browser client with React, TypeScript, and Vite.
- Use React Router for Overview, Providers, Audio Lab, Model Lab, and Session Test views; use TanStack
  Query for server state and Lucide icons for controls.
- Keep the interface dense, restrained, responsive, keyboard-usable, and product-neutral. It is an
  operations tool, not a marketing page or digital-human product UI.
- Provider management supports schema-driven create/edit, enable/disable, delete, default selection,
  masked credentials, validation, and connection tests.
- Overview shows LiveKit reachability, configured/default capability state, and recent test status
  without exposing secrets.

### Test Tools

- Audio Lab supports microphone and speaker selection, browser permission/error states, live input
  level, record/stop, local playback, remote playback sink routing, and captured audio metadata.
- Model Lab tests one configured provider instance at a time:
  - ASR records or uploads supported audio and reports transcript plus total timing.
  - LLM accepts system/user text, renders streamed or complete output, and reports first-token and
    total timing where available.
  - TTS accepts text, plays returned audio, and reports synthesis timing and audio metadata.
- Session Test preserves the existing LiveKit microphone publication, remote playback, wake-mode,
  state-event, reconnect, interruption, and cleanup contracts.
- Model and audio test content is transient and is not persisted by default.

### Deployment Cleanup

- Remove model worker entry points, model preparation/locking tools, tracked model manifest,
  model-specific Dockerfiles, and ASR/TTS/LLM/model-check services from the supported framework
  deployment.
- Preserve ignored local model artifacts and unrelated user data on disk.
- The reference Compose stack contains only framework-owned services and LiveKit; remote provider
  URLs are configured through the console/database.
- Documentation must describe provider protocols and external prerequisites without model startup
  instructions.

## Acceptance Criteria

- [ ] Installing core/runtime dependencies does not install CosyVoice, sherpa-onnx, model download
      tooling, PyTorch, CUDA, or a local LLM runtime.
- [ ] Repository-supported commands and Compose configuration do not start ASR, LLM, or TTS model
      processes.
- [ ] Provider registry schemas and SQLite instance CRUD validate adapter/capability compatibility,
      URL schemes, enabled state, and the one-default-per-capability invariant.
- [ ] AES-GCM encryption, key creation/loading, wrong-key/tamper failure, hidden-sentinel update, API
      masking, cache expiry, and log redaction have focused tests.
- [ ] Provider connection tests enforce bounded timeouts, disabled redirects, response-size limits,
      and structured errors without returning credentials.
- [ ] Agent jobs resolve current defaults and compose the supported remote STT/LLM/TTS adapters;
      missing or invalid defaults fail explicitly before a session starts.
- [ ] ASR, LLM streaming, and TTS model-test APIs are covered by deterministic mocked endpoint tests
      including success, timeout, malformed response, and provider error cases.
- [ ] The React console implements Overview, Providers, Audio Lab, Model Lab, and Session Test with
      loading, empty, success, disabled, and error states.
- [ ] Browser tests verify AEC/NS/AGC capture, one LiveKit microphone track, recording/playback
      cleanup, output routing fallback, provider form masking, model test results, reconnect behavior,
      and desktop/mobile layouts without overlap.
- [ ] Ruff, strict mypy, pytest, frontend lint/type-check/tests/build, Compose validation, and
      Playwright visual/browser verification pass.

## Out Of Scope

- Starting or supervising model processes; CUDA, PyTorch, CosyVoice, Paraformer, Ollama, or vLLM
  installation.
- Bundling a large set of vendor SDKs in the first milestone.
- Remote/multi-user console exposure, authentication administration, RBAC, tenants, billing, audit
  administration, or multi-credential load balancing.
- Users, devices, OTA, knowledge bases, role templates, avatar rendering, personas, or downstream
  product navigation.
- Persisting test prompts, transcripts, recordings, or synthesized audio by default.
- Copying either reference project's implementation stack or visual design verbatim.

## Risks And Deferred Items

- A localhost operator can intentionally configure private-network URLs. Requests still require
  strict schemes, timeouts, redirect policy, size limits, and secret-safe logging.
- Existing deployments using model workers are intentionally broken by this pre-release boundary
  correction; migration documentation must point them to external provider services.
- Future vendor adapters and external secret stores must register through typed code contracts, not
  dynamic executable configuration.
