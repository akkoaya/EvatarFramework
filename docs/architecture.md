# EvatarFramework Architecture

## Boundary

EvatarFramework consumes model capabilities; it does not deploy them. External
systems own model processes, downloads, GPUs, scaling, and health supervision.
The framework owns provider contracts, encrypted local configuration, LiveKit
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

Batch ASR, chat completions, and speech synthesis use OpenAI-compatible HTTP
contracts. Realtime Agent ASR uses the versioned framework WebSocket protocol.
Outbound requests use bounded timeouts, disabled redirects, response limits,
structured errors, and secret-safe logging.

## Session And Audio

LiveKit `AgentSession` remains the only turn executor. It owns VAD, STT, LLM,
TTS, history, playback, interruption, and idle state. Framework events are
read-only projections, not another state machine.

Chrome owns AEC, NS, and AGC for browser capture. The optional Windows Native
Gateway owns its fixed WASAPI endpoints and WebRTC audio processing. Neither
path changes the external-provider boundary.
