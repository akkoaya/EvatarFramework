# EvatarFramework Architecture

## Boundary

EvatarFramework consumes model capabilities; it does not deploy model services.
External systems own LLM processes, GPUs, scaling, and health supervision.
Sherpa-onnx STT and MeloTTS TTS are local exceptions: the Agent Worker loads their
configured ONNX files on CPU. The framework owns provider contracts, encrypted local configuration, LiveKit
composition, and diagnostic tools.

```text
React console
    -> localhost FastAPI
        -> ProviderService -> SQLite + AES-GCM SecretStore
        -> bounded protocol clients -> external provider URLs

LiveKit job -> current enabled defaults -> STT / LLM / TTS adapters
            -> one AgentSession -> versioned framework events
```

Core imports remain lightweight. Provider/runtime modules own HTTP,
cryptography, FastAPI, and LiveKit dependencies. Configuration cannot load
arbitrary Python modules; supported adapters are registered in code.

## Provider Model

Each stored provider instance has a capability, adapter ID, display name, base
URL, model ID, settings, encrypted secrets, enabled state, and default state.
SQLite enforces at most one default per capability. A session may start only
when ASR, LLM, and TTS each have a valid enabled default.

Public APIs mask credentials. Decryption happens only at validation or invocation
boundaries. The local AES-GCM implementation is behind `SecretStore`, allowing a
future Vault, cloud secret manager, or operating-system keyring implementation.

## Protocols

Batch ASR and chat completions use OpenAI-compatible HTTP contracts. Realtime Agent ASR uses either
the legacy versioned framework WebSocket protocol or the plugin package's in-process
sherpa-onnx streaming adapter. Speech synthesis uses OpenAI-compatible HTTP or the
plugin package's in-process sherpa-onnx MeloTTS adapter with the official VITS `.onnx`,
lexicon, tokens, and rule-FST files. The VITS API is offline, so the adapter emits one
PCM segment per sentence and never creates a second playback queue.
Outbound requests use bounded timeouts, disabled redirects, response limits,
structured errors, and secret-safe logging.

The private runtime resolver is the only layer that imports LiveKit-facing external plugin types.
Provider schemas, stored records, REST DTOs, diagnostics, and application commands remain
EvatarFramework-owned and contain no LiveKit types or dynamic Python module names.

## Session And Audio

LiveKit `AgentSession` remains the only turn executor. It owns VAD, STT, LLM,
TTS, history, playback, interruption, and idle state. Framework events are
read-only projections, not another state machine.

Chrome owns AEC, NS, and AGC for browser capture. The optional Windows Native
Gateway owns its fixed WASAPI endpoints and WebRTC audio processing. Neither
path changes the external-provider boundary.
