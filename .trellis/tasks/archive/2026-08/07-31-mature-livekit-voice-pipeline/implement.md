# Implementation plan

## Phase 1: Baseline and protocol

- [x] Pin LiveKit Server v1.13.4 and document the SDK/server compatibility matrix.
- [x] Audit the current event publish options and JS subscription path; add a
  protocol test for the reliable session-event topic.
- [x] Correct job outcome classification for normal leave versus worker/network
  failure and cover unique-room redispatch behavior.
- Validation: focused deployment, token, event, and lifecycle tests.
- Rollback point: server image and protocol/lifecycle changes remain isolated.

## Phase 2: Turn handling and event projection

- [x] Introduce explicit, version-compatible turn-handling defaults.
- [x] Wire local turn detection, preemptive LLM, VAD interruption, and false
  interruption recovery into the existing AgentSession.
- [x] Project interim/final transcription and per-turn correlation IDs without
  admitting interim text to history.
- [x] Add additive `stage_failed` and stage-latency event contracts.
- Validation: turn config, event compatibility, transcript, and metric unit tests.

## Phase 3: Streaming, cancellation, and recovery

- [x] Audit the existing LLM stream and add spoken-text filtering/segmentation at
  the supported LiveKit node boundary.
- [x] Ensure provider cancellation closes in-flight TTS transport and discards
  stale bounded audio; preserve startup speaker conditioning.
- [x] Apply one bounded retry only to retryable provider failures and keep the
  AgentSession listening after exhaustion.
- Validation: streaming chunk, segmentation, retry, cancellation, interruption,
  and provider-failure tests.
- Rollback point: filtering, retry, and buffer changes are independently gated.

## Phase 3b: Edge TTS replacement

- [x] Implement a sherpa-onnx MeloTTS VITS LiveKit adapter based on the contract
  patterns in CoreWorxLab/local-livekit-plugins.
- [x] Register MeloTTS provider schema, diagnostics, runtime composition, tests,
  and documentation; keep Piper as an optional rollback adapter.
- [x] Configure the official `vits-melo-tts-zh_en` model and verify
  sentence-streamed PCM, bounded cancellation, CPU-only inference, and real
  first-audio latency.
- [x] Remove CosyVoice2/3 local runtime assets after target validation. Code, tests,
  provider schema, diagnostics, docs, failed build container, and image have been
  removed.

## Phase 3c: Edge STT replacement

- [x] Benchmark the official sherpa-onnx streaming Chinese Zipformer INT8 model
  with real 16 kHz audio and confirm CPU-only inference.
- [x] Implement a LiveKit streaming STT adapter with bounded buffering, interim
  results, explicit finalization, cancellation, and one recognizer per Worker job.
- [x] Replace FunASR provider schema, diagnostics, runtime composition, health,
  tests, and documentation with local sherpa model paths.
- [x] Migrate the default ASR provider and pass real browser microphone E2E.
- [x] After validation, remove FunASR code and local runtime assets without
  changing LiveKit VAD, Ollama, Piper, or LiveKit Server.

## Phase 4: Health and telemetry

- [x] Add concurrent bounded probes and `GET /api/voice/health` with stable
  component states and errors.
- [x] Add nonblocking sanitized JSONL session reports. Optional OTel export remains
  deferred because no local exporter is configured.
- [x] Record stage durations, retries, cancellation, and job
  outcome using the shared correlation ID.
- Validation: API schema, timeout, redaction, writer-failure, and aggregation tests.

## Phase 5: Browser and acceptance tooling

- [x] Extend the typed browser event reducer for readiness, interim/final text,
  stage latency, and recoverable failures.
- [x] Render backend-derived state without treating local UI connection state as
  provider readiness.
- [ ] Add fixed-track browser E2E plus interruption, provider-stop, redispatch,
  performance-report, and 30-minute soak tooling.
- Validation: frontend unit tests, browser build/typecheck, E2E smoke, and manual
  service-backed acceptance commands.

## Final gates

- [x] Run focused Python and frontend tests after each phase.
- [x] Run the full project test, lint/typecheck, and Trellis quality checks.
- [x] Record service-backed tests that cannot run in the final handoff.
- [x] Update active backend/frontend voice contract specs with verified behavior.
- [x] Do not commit unless explicitly requested.
