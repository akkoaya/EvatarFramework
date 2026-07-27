# LiveKit Digital Human Voice Foundation

## Goal

Deliver a local-first voice interaction foundation based on LiveKit Agents for a Windows x64 digital-human appliance. It must support a native appliance audio path and a localhost browser path, while leaving avatar rendering and lip-sync to a later consumer of stable audio/session events.

## Background and Constraints

- The repository is an empty Python starter with no existing application architecture.
- The target appliance is Windows x64 with an NVIDIA GPU of at least 12 GB VRAM.
- LiveKit Server runs locally in a fixed Linux container under WSL2.
- The default language is Mandarin with English terms.
- The default model stack is sherpa-onnx streaming ASR, CosyVoice lightweight streaming TTS, and a Qwen 3B-class GGUF model served through llama.cpp.
- Browser access is localhost-only in the first release.
- WebRTC AEC3, NS, and AGC2 require a native WebRTC AudioProcessing integration; an unmaintained Python wheel is not an acceptable implementation.

## Requirements

### Runtime and configuration

- Provide a Python package with `pydantic-settings` configuration for LiveKit, audio, wake lifecycle, model endpoints/paths, speaker matching, memory, logging, and data directories.
- Provide structured logs with session/component/error context and redaction of raw audio and full transcripts by default.
- Provide health checks and structured errors for unavailable model, LiveKit, audio-device, and persistence dependencies.

### Audio and LiveKit

- Provide a working Windows native audio gateway for one configured WASAPI capture endpoint and one configured render endpoint in shared event-driven mode. Native audio is disabled unless both immutable endpoint IDs are configured.
- The gateway must supply the microphone near-end stream and actual speaker render reference to AEC3, followed by NS and AGC2 processing.
- The gateway and Python client communicate over separate capture, render, and control named pipes using a versioned protocol. Audio frames carry an integer monotonic timestamp, stream epoch, sequence, and exactly 10 ms of 48 kHz mono PCM16.
- Device loss must fail closed, never switch to a default endpoint, and retry the configured endpoint indefinitely with bounded exponential backoff. Recovery starts a new stream epoch and discards stale audio.
- Provide a Python LiveKit client bridge for processed appliance audio and a localhost browser client using browser-native echo cancellation, noise suppression, and automatic gain control.
- The Agent pipeline must expose VAD, speech start/stop, TTS chunk, playback, interruption, and session lifecycle events for future avatar consumers.

### Agent pipeline

- Integrate Silero VAD with LiveKit Agents lifecycle.
- Use LiveKit Agents STT, LLM, and TTS interfaces as the only model contracts. Local models either use an official LiveKit plugin such as the OpenAI-compatible plugin or implement the corresponding LiveKit base class with explicit failure reporting.
- Preserve LiveKit Barge-in behavior and stop pending TTS/playback when the user interrupts.
- Support `wake_each_turn` and `continuous` modes. Continuous mode sleeps after a configurable idle timeout (default 60 seconds); explicit goodbye and room disconnect also end the session.
- Use openWakeWord at the appliance edge and Agent-side for browser audio.

### Speaker identity

- Provide explicit multi-utterance registration, cancellation, completion, deletion, and matching APIs.
- Persist normalized ECAPA-TDNN embeddings in FAISS and identity metadata in SQLite.
- Support session-only anonymous speaker labels (`guest-1`, `guest-2`, etc.) without persistence.
- Treat speaker matching as identity enrichment, not access control; unmatched speakers remain valid guests.

### Memory and privacy

- Persist registered identity profile data.
- Keep memory disabled by default. When enabled, persist only structured summaries and user preferences, never raw audio or full transcripts.
- Provide deletion of identity, embeddings, summaries, and preferences through a single data-management boundary.

### Browser and deployment

- Provide a localhost browser client for microphone permission, LiveKit connection, mode selection, session status, registration, and health/error display.
- Provide WSL2/LiveKit configuration, model-directory conventions, Windows startup scripts, and local health checks.

## Acceptance Criteria

- [ ] A local smoke test starts LiveKit, the Agent, and model adapter stubs and completes a bidirectional streamed conversation.
- [ ] The native gateway captures and renders through fixed WASAPI endpoints, processes actual render-reference/capture frames through pinned WebRTC APM, and fails clearly rather than running passthrough when APM or a configured device is unavailable.
- [ ] Protocol v2 rejects malformed/version-mismatched frames, isolates capture/render/control backpressure, and never emits frames from a prior stream epoch after recovery.
- [ ] A native `appliance-audio` participant publishes processed capture and renders subscribed Agent audio in a real local LiveKit room; playback cancellation reaches the gateway on Barge-in.
- [ ] Deterministic WAV fixtures and reports cover delay/drift, AEC, NS, AGC, queue pressure, disconnect/reconnect, and long-running stability. Target-appliance acoustic qualification remains a release gate until that hardware is available.
- [ ] Browser mode obtains microphone permission on localhost, joins the local room, supports wake and continuous modes, and handles Barge-in.
- [ ] Wake lifecycle, idle timeout, goodbye, disconnect, and error transitions are covered by unit tests.
- [ ] A registered identity can be created from multiple utterance embeddings, matched, deleted, and excluded from future matches.
- [ ] Anonymous speakers receive distinct session-scoped labels and no anonymous embedding survives session shutdown.
- [ ] Memory off loads only identity profile data; memory on loads and writes summaries/preferences without storing complete transcripts.
- [ ] Logs contain correlation fields and redact raw audio/full transcripts by default.
- [ ] The public event contract exposes audio/VAD/speaker/TTS/interruption/session events without coupling to avatar rendering.
- [ ] Tests cover configuration, frame contracts, LiveKit-driven wake policy, persistence, official model plugin boundaries, integration failures, and reconnect/device failure paths.

## Out of Scope

- Avatar rendering, lip-sync, facial animation, or scene composition.
- LAN browser access, public authentication, multi-tenant hosting, and cloud LiveKit deployment.
- Strong speaker authentication or security decisions based solely on voiceprint similarity.
- Persisting raw audio or complete conversation transcripts.
- Packaging sherpa-onnx, llama.cpp, or CosyVoice workers as part of the native-audio milestone.
- Claiming final room-acoustic performance before the target appliance microphone, speaker, and room are available.
