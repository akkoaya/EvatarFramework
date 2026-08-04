# Mature LiveKit voice pipeline

## Goal

Make the browser voice session production-ready while retaining the existing
LiveKit `STT -> LLM -> TTS` cascade and `AgentSession` as the sole session
executor. Users must see truthful readiness, live transcription, stage latency,
and recoverable provider failures, and they must be able to interrupt playback
without leaving the room unusable.

## Background

- The original browser path used LiveKit, FunASR, Ollama/Qwen2.5, and
  CosyVoice2, and each provider passes an isolated probe.
- Runtime evidence showed FunASR around 722 ms, LLM around 481 ms, and a full
  CosyVoice2 probe around 2.65 s on the target machine.
- LiveKit Server is pinned to v1.8.0 while Python RTC 1.1.13, Agents 1.6.7, and
  JS Client 2.15.6 are in use. Runtime logs contain unsupported data-packet
  warnings and classify a normal departure as an agent failure.
- The edge target cannot afford FunASR's duplicate online/offline PyTorch ASR,
  VAD, punctuation, and speaker-verification model stack.

## Requirements

### R1. Protocol and lifecycle

- Pin LiveKit Server to v1.13.4 without changing the provider model set.
- Reliable session events must reach the browser without unsupported-packet
  warnings.
- Distinguish normal leave, browser/network disconnect, worker failure, and
  provider failure. A normal leave is a successful job outcome.
- Each browser session uses a unique room and remains eligible for automatic
  agent redispatch after a worker failure.

### R2. Turn handling and interruption

- Configure the local turn detector explicitly with dynamic endpointing defaults
  of 0.3 s minimum, 2.0 s maximum, and alpha 0.9.
- Enable preemptive LLM generation while keeping TTS non-preemptive.
- Use VAD interruption while the local STT lacks aligned word timestamps, with 0.3 s
  minimum interruption speech and 1.0 s false-interruption recovery.
- Chinese interruption behavior must not depend on a word-count threshold.
- Interim transcripts are visible to the browser but never enter conversation
  history; only final transcripts feed the LLM.

### R3. Streaming and latency

- Assign one correlation ID per user turn and preserve it across speech start,
  interim/final ASR, LLM TTFT, TTS TTFB, playback, interruption, and failures.
- Stream LLM tokens into natural text segmentation without waiting for the full
  answer; omit reasoning, empty chunks, and Markdown that is unsuitable for
  speech.
- Replace CosyVoice2 and Piper's primary path with a local sherpa-onnx MeloTTS
  VITS adapter. MeloTTS must synthesize sentence chunks to PCM without GPU use,
  preserve cancellation, and remain compatible with AgentSession text streaming.
  The full PyTorch MeloTTS package is not installed; the optional legacy Piper
  adapter may remain only as a rollback path.
- TTS uses bounded buffering and cancellation closes the provider stream and
  discards queued audio.
- Replace FunASR with one in-process sherpa-onnx streaming Chinese Zipformer
  INT8 model on CPU. Keep `qwen2.5:1.5b-instruct-q4_K_M`; run Piper through
  ONNX Runtime on CPU so speech does not contend for the target edge GPU.
- Remove FunASR provider adapters, tests, documentation, local repository, model
  cache, service process, and PyTorch ASR environment after sherpa validation.
- Remove the CosyVoice2/3 provider adapters, tests, documentation, model assets,
  third-party checkout, running container, and Docker images from the local
  deployment. Do not preserve a CosyVoice compatibility path.

### R4. Health, errors, and telemetry

- Add `GET /api/voice/health` covering LiveKit, Agent Worker, ASR, LLM, and TTS.
  Each component reports `ready`, `degraded`, or `unavailable`, probe latency,
  a stable error code when relevant, and observation time.
- Preserve session event schema v1 and add transcript partial/final,
  stage-failed, and correlation data additively.
- A provider timeout or 5xx receives at most one bounded retry. Exhaustion emits
  a structured recoverable error and returns the session to listening instead
  of terminating it.
- Write local structured session telemetry (OpenTelemetry when configured and a
  JSONL report) for stage latency, cancellation, reconnection, GPU OOM, and job
  outcome without persisting audio or full transcript text.
- The browser displays backend-derived readiness, interim/final transcripts,
  stage latency, and recoverable errors.

## Acceptance Criteria

- [ ] Deployment config uses LiveKit Server v1.13.4 and protocol tests show no
  unsupported data-packet warning for session events.
- [ ] Normal browser departure completes successfully; worker and provider
  failures remain distinguishable and agent redispatch occurs within 15 s.
- [ ] Unit tests cover explicit turn configuration, sherpa interim/final mapping,
  streamed LLM text segmentation, TTS cancellation, and event v1 compatibility.
- [ ] Browser E2E with a fixed audio track observes microphone, interim ASR,
  final ASR, LLM, first audio, and playback completion in order.
- [ ] Playback interruption stops stale audio within 300 ms at p95; false
  interruption resumes without duplicated spoken text.
- [ ] Stopping each provider or the worker produces a visible recoverable state,
  no infinite retry, and no forced session destruction for provider failures.
- [ ] Performance report meets: partial ASR p95 <= 700 ms, final ASR p95 <=
  900 ms, LLM TTFT p95 <= 700 ms, TTS TTFB p95 <= 1.5 s, and speech-end to first
  audio p50 <= 2 s / p95 <= 3 s.
- [ ] A 30-minute soak has no OOM, stuck audio, orphaned room/job, missing event,
  or duplicate event.

## Out of Scope

- Native-audio clients and non-browser transports.
- End-to-end speech-to-speech models.
- Automatic model-service process management.
- QwenAudio persistent background sessions, work queues, and result injection.
- Model training or fine-tuning. Piper voice selection uses an existing Chinese
  ONNX voice and does not train or clone a voice.

## Constraints

- Preserve `AgentSession` as the only conversation lifecycle owner.
- Maintain backward compatibility with session event schema v1.
- Do not introduce a second ASR service or endpoint detector around AgentSession.
- Do not commit changes unless the user requests a commit.
