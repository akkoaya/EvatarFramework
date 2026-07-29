# EvatarFramework Architecture

## Boundary

EvatarFramework standardizes real-time voice interaction around LiveKit Agents.
It owns reusable contracts and reference integrations. It does not own a
digital-human renderer, character model, product frontend, persona, or
business-specific conversation policy.

LiveKit Agents AgentSession is the only turn executor. It owns VAD, STT, LLM,
TTS, history, playback, Barge-in, and idle behavior. Framework events are
read-only projections of that lifecycle, not a second state machine.

## Dependency Direction

~~~text
core
  ^-- providers
  ^-- integrations/livekit
  ^-- integrations/native_audio
          ^-- runtime
          ^-- workers
          ^-- examples and deployment
~~~

Core imports only the standard library and lightweight declared dependencies.
It must remain importable without LiveKit, FastAPI, PyTorch, FAISS,
sherpa-onnx, CosyVoice, CUDA, or native binaries.

Providers implement replaceable capabilities. Integrations connect core
contracts to LiveKit or endpoint transports. Runtime modules compose those
pieces. Workers expose narrow model-service boundaries and never own an
AgentSession.

## Supported Surfaces

| Surface | Stability | Purpose |
| --- | --- | --- |
| evatar_framework top-level exports | Stable core | Audio, events, errors, settings |
| integrations.livekit | Supported integration | AgentSession composition and transport |
| integrations.native_audio | Supported optional integration | Native participant and pipe client |
| providers | Replaceable reference APIs | ASR, wake, speaker, memory |
| runtime, workers, tooling | Reference implementation | Runnable local stack and maintenance tools |
| examples | Non-product examples | External-consumer behavior validation |

No runtime, worker, FastAPI application, deployment helper, or hardware SDK is
re-exported from the top-level package.

## Event Flow

AgentSession callbacks are synchronously projected into immutable SessionEvent
records. The LiveKit integration publishes encoded records on the configurable
reliable topic whose default is evatar.framework.session.events. A downstream
application decodes the records without importing the Agent runtime.

Events may describe session state, user and agent speech, wake/sleep, speaker
identity, optional privacy-enabled transcript deltas, TTS timing, playback,
interruption, and structured errors. Raw audio and complete transcripts are
not included by default.

## Reference Topology

The reference browser publishes a Chrome-processed microphone track to
LiveKit. Chrome owns AEC, NS, and AGC for this path. The Agent composes Silero,
Streaming Paraformer, an OpenAI-compatible LLM, and CosyVoice2 through LiveKit
contracts.

The optional Windows Native Gateway owns fixed WASAPI endpoints. It applies
WebRTC AEC3, NS, and AGC2 with an actual render reference, then exchanges 10 ms
48 kHz mono PCM16 frames with the Python native participant over three local
named pipes. It is disabled unless fully configured and healthy.

## Downstream Evatar

The standalone Evatar product should:

1. Depend on a pinned evatar-framework package version.
2. Supply product prompts, characters, assets, navigation, and rendering.
3. Join LiveKit as its own client and subscribe to framework session events.
4. Map speech, timing, speaker, and interruption events into animation state.
5. Use explicit command APIs for control instead of mutating internal runtime
   state.

That integration must not require changes to core or AgentSession ownership.
