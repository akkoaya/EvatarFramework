# External LiveKit model plugins and framework facade

## Goal

Create a separate `D:\Project\MyProject\EvatarFramework-plugins` repository that adapts
independently deployed FunASR and CosyVoice2 services to the internal realtime voice runtime, while
keeping every application-facing API, configuration field, DTO, import, and command owned by
EvatarFramework. LiveKit remains an internal orchestration detail.

## Background

- EvatarFramework no longer starts, supervises, downloads, or packages model processes. ASR, LLM,
  and TTS are independently deployed services selected by URL-based provider records.
- The existing `remote-streaming-asr` wire protocol is Evatar-specific, not a LiveKit standard.
- LiveKit plugins implement `stt.STT` / `stt.RecognizeStream` or `tts.TTS`; LiveKit does not prescribe
  the vendor wire protocol.
- FunASR publishes a native realtime WebSocket protocol using JSON control messages and binary PCM,
  plus an OpenAI-compatible batch transcription endpoint.
- CosyVoice2 publishes FastAPI `/inference_*` endpoints that stream raw PCM. These endpoints are not
  OpenAI-compatible.
- `CoreWorxLab/local-livekit-plugins` is a useful structural reference, but it loads models in the
  agent process. This project must instead connect to remote model services.

## Requirements

### Repository And Dependency Boundary

- Create a standalone Git repository named `EvatarFramework-plugins` with package namespace
  `evatar_framework_plugins`.
- The plugin repository may depend on LiveKit Agents and protocol clients, but must not depend on or
  install FunASR, CosyVoice2, PyTorch, CUDA, model files, or model download tooling.
- FunASR and CosyVoice2 services remain separately installed and started by their owners.
- Align the plugin package with EvatarFramework's current Python 3.11+ and LiveKit Agents 1.6 runtime.

### FunASR Plugin

- Provide a LiveKit STT implementation that connects to the official FunASR WebSocket protocol.
- Accept mono PCM frames, start a configured `online` or `2pass` request, forward frames without
  buffering the full utterance, and send the official end-of-speech control message.
- Map online/2pass-online results to interim transcripts and final/offline-correction results to
  final transcripts without exposing FunASR payloads to framework callers.
- Support endpoint URL, mode, sample rate, chunk sizing/look-back, ITN, hotwords, language hint,
  authentication header, connection timeout, and clean cancellation.
- Support LiveKit batch recognition by driving the same stream lifecycle over an audio buffer.

### CosyVoice2 Plugin

- Provide a LiveKit TTS implementation for the official CosyVoice2 FastAPI service.
- Support `sft`, `zero_shot`, `cross_lingual`, `instruct`, and `instruct2` request modes with explicit
  validation of each mode's required speaker, prompt text, prompt audio URL, or instruction.
- Consume the server's chunked raw PCM response incrementally and emit audio frames using the
  configured sample rate and mono channel contract.
- Fetch zero-shot prompt audio only from an explicitly configured HTTP(S) URL, with bounded timeout,
  response size, redirects disabled, and no local filesystem path contract.
- Propagate cancellation and convert connection, status, timeout, and malformed-response failures
  into LiveKit plugin errors internally.

### EvatarFramework Facade

- Add static, code-owned `funasr-streaming` ASR and `cosyvoice2` TTS adapter definitions to the
  existing provider registry. Configuration must not import arbitrary modules.
- Resolve these adapter IDs inside the private runtime composition layer by optionally importing
  `evatar_framework_plugins`; produce an actionable dependency error when it is not installed.
- Keep OpenAI-compatible LLM and existing OpenAI ASR/TTS providers working unchanged.
- Provider schemas, REST requests/responses, console forms, diagnostics, and documented startup
  commands must refer only to EvatarFramework capabilities, adapter IDs, URLs, and settings.
- Top-level `import evatar_framework` must remain lightweight and must not load LiveKit or the plugin
  package. No public EvatarFramework type annotation may require a `livekit.*` type.
- Replace the Evatar-specific realtime ASR adapter in runtime composition for the new FunASR path;
  retain compatibility with existing stored `remote-streaming-asr` records during this milestone.

### Diagnostics And Documentation

- Existing provider test APIs must test FunASR batch transcription and CosyVoice2 synthesis through
  their configured remote endpoints without starting a model.
- Document separate installation and startup responsibilities, plugin installation, provider URLs,
  supported modes, and end-to-end EvatarFramework commands.
- Include a minimal internal integration example, but application examples must invoke
  EvatarFramework commands/APIs rather than construct LiveKit sessions or plugin objects.

## Acceptance Criteria

- [ ] `EvatarFramework-plugins` installs with no FunASR, CosyVoice2, Torch, CUDA, or model dependency.
- [ ] Deterministic tests prove FunASR start/audio/end messages, interim/final mapping, batch
      recognition, authentication, timeout, cancellation, and malformed-message behavior.
- [ ] Deterministic tests prove CosyVoice2 mode payloads, prompt retrieval bounds, incremental PCM
      emission, status/timeout/cancellation handling, and conditional configuration validation.
- [ ] EvatarFramework provider CRUD/schema supports `funasr-streaming` and `cosyvoice2`, with secrets
      masked and invalid settings rejected before runtime composition.
- [ ] Runtime resolution constructs the two external plugin adapters only inside the internal
      integration layer and reports a clear missing-extra error when unavailable.
- [ ] Existing OpenAI-compatible providers and stored `remote-streaming-asr` records remain covered
      and operational.
- [ ] Public API isolation tests prove `import evatar_framework` loads neither `livekit` nor
      `evatar_framework_plugins`, and public API signatures/DTOs contain no LiveKit types.
- [ ] Provider diagnostic endpoints exercise real vendor protocol shapes through mocked remote
      servers and never expose credentials or vendor/LiveKit objects in responses.
- [ ] Both repositories pass Ruff, strict mypy, pytest, and compileall; main frontend checks continue
      to pass when schema-driven fields are rendered.
- [ ] Documentation gives separate FunASR, CosyVoice2, plugin, Evatar agent, web, and LiveKit-server
      startup responsibilities while presenting only EvatarFramework APIs to application callers.

## Out Of Scope

- Bundling, launching, supervising, downloading, or health-managing FunASR/CosyVoice2 models.
- Shipping CUDA images or copying upstream model-server implementations into either repository.
- A dynamic plugin marketplace, arbitrary entry-point loading, or Python module names in database
  configuration.
- Removing LiveKit from EvatarFramework's private runtime implementation or deployment internals.
- Persisting prompt audio in EvatarFramework or supporting local prompt file paths.
- Hot-swapping providers in an already running Agent job.

## Risks And Deferred Items

- FunASR server variants differ slightly in `is_final` behavior; mapping is anchored primarily on
  documented mode names and covered by fixtures for official Python runtime payloads.
- CosyVoice2's official FastAPI API has no version negotiation or machine-readable audio metadata;
  sample rate is explicit provider configuration and defaults to 22050 Hz.
- Text-input streaming for CosyVoice2 is deferred because the official FastAPI sample accepts the
  complete text before streaming audio. Audio output remains incremental.
- Publishing the plugin package to an index is deferred; local editable installation is the first
  supported workflow.
