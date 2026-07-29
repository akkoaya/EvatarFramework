# EvatarFramework

EvatarFramework is a reusable, LiveKit-native framework for real-time voice
interaction. It provides stable audio, event, configuration, error, provider,
and LiveKit integration boundaries while leaving product UX, avatars,
characters, prompts, and business behavior to downstream applications.

The repository contains both an installable Python SDK and a runnable reference
stack. LiveKit Agents AgentSession is the sole owner of turn detection, history,
model orchestration, playback, interruption, and idle behavior. EvatarFramework
does not implement a second conversation state machine.

## Architecture

~~~text
downstream application / reference browser
                    |
          framework event contracts
                    |
       LiveKit integration + AgentSession
        /          |          |          \
      ASR          LLM        TTS       optional providers
        \          |          /          wake/speaker/memory
             reference runtime

optional Windows endpoint adapter:
WASAPI <-> AEC3/NS/AGC2 <-> named pipes <-> LiveKit participant
~~~

Package ownership follows one direction:

- evatar_framework.core: lightweight stable contracts; no LiveKit, model,
  FastAPI, PyTorch, FAISS, sherpa-onnx, CUDA, or native dependency.
- evatar_framework.integrations: supported LiveKit and optional native-audio
  integration APIs.
- evatar_framework.providers: replaceable reference provider adapters.
- evatar_framework.runtime: runnable reference Agent and token/health API.
- evatar_framework.workers: local model worker entry points.
- evatar_framework.tooling: model preparation, validation, acoustic, and
  soak-test tools.
- examples/browser-voice-client: neutral Chrome voice client proving browser
  audio and LiveKit behavior. It is not an Evatar product frontend.

Future digital-human application Evatar belongs in a separate repository. It
should depend on a pinned evatar-framework release, subscribe to framework
events, and own rendering, animation, persona, assets, and navigation.

See [the architecture boundary](docs/architecture.md) and
[the breaking migration guide](docs/migration-to-framework.md) for the complete
contract map.

## Public API

Only the symbols exported from evatar_framework are stable core contracts:

~~~python
from evatar_framework import (
    AudioFrame,
    AudioSource,
    EventKind,
    FrameworkError,
    SessionEvent,
    Settings,
    decode_session_event,
    encode_session_event,
)
~~~

LiveKit and provider APIs are supported through explicit imports from
evatar_framework.integrations and evatar_framework.providers. Runtime, worker,
and tooling modules are reference implementation details and are not part of
the stable top-level SDK surface.

Events are immutable, versioned, and serializable without importing the Agent
runtime. The default reliable LiveKit topic is
evatar.framework.session.events; it is configurable through
EVATAR_FRAMEWORK_SESSION_EVENT_TOPIC. Events do not include raw audio or full
transcripts by default.

## Development

~~~powershell
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m mypy src
python -m pytest -q
python -m compileall src tests
npm --prefix examples/browser-voice-client ci
npm --prefix examples/browser-voice-client run build
~~~

Install .[runtime] for the reference LiveKit runtime, .[asr-worker] for the
Streaming Paraformer worker, .[identity] for ECAPA/FAISS support, and .[models]
for model preparation.

## Reference Providers

The checked-in reference profile demonstrates these replaceable providers:

- CPU streaming ASR: sherpa-onnx Streaming Paraformer.
- LLM: an OpenAI-compatible endpoint, tested with Ollama/Qwen and vLLM.
- GPU TTS: CosyVoice2 behind the reference worker API.
- VAD: the official LiveKit Silero plugin.
- Wake word: openWakeWord.
- Optional identity: SpeechBrain ECAPA-TDNN with FAISS.

Model artifacts live under the ignored models/ directory. Only
models/manifest.json is tracked. Prepare and lock artifacts with:

~~~powershell
python -m pip install -e ".[models]"
python -m evatar_framework.tooling.prepare_models
python -m evatar_framework.tooling.models lock --model-dir models --manifest models/manifest.json --output models/runtime-lock.json
python -m evatar_framework.tooling.models verify --model-dir models --lock models/runtime-lock.json --manifest models/manifest.json
~~~

For fixed-voice CosyVoice2, place an authorized 16 kHz mono reference WAV at
models/voice/prompt.wav and set EVATAR_FRAMEWORK_TTS_PROMPT_TEXT to its exact
transcript. The WAV remains untracked.

## Reference Runtime

Copy .env.example to .env only when overriding defaults. The local reference
services can run directly:

~~~powershell
python -m uvicorn evatar_framework.workers.paraformer:app --host 127.0.0.1 --port 9001
python -m uvicorn evatar_framework.workers.cosyvoice:app --host 127.0.0.1 --port 9002
python -m evatar_framework.runtime.agent dev
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
~~~

Ollama exposes its OpenAI-compatible API at http://127.0.0.1:11434/v1. The
reference Qwen setting uses reasoning_effort=none so short voice turns return
spoken assistant content promptly.

The optional Docker profile provides LiveKit, the reference workers, Agent, and
web API:

~~~powershell
docker compose -f deploy/livekit/docker-compose.yml config
docker compose -f deploy/livekit/docker-compose.yml up --build --wait
~~~

The browser client is served at http://127.0.0.1:8000. Chrome owns microphone
capture, playback, AEC, noise suppression, and automatic gain. Agent-side AEC
must not be added to this path.

## Optional Native Audio

The Windows Native Gateway is an optional endpoint adapter, disabled by
default. It owns fixed WASAPI endpoints and applies WebRTC AEC3, NS, and AGC2
before publishing audio. It uses protocol v3 and the named pipes
evatar.framework.audio.capture, evatar.framework.audio.render, and
evatar.framework.audio.control.

The gateway requires the immutable WebRTC revision and complete static library
described by native/audio_gateway/webrtc-apm.lock.json. It fails closed when
APM is missing:

~~~powershell
native/audio_gateway/bootstrap-webrtc.ps1 -SourceRoot C:\src\webrtc
cmake -S native/audio_gateway -B native/audio_gateway/build-msvc -DEVATAR_FRAMEWORK_WITH_WEBRTC=ON -DWEBRTC_APM_INCLUDE_DIR=C:\src\webrtc -DWEBRTC_APM_LIBRARY=C:\path\to\evatar_framework_audio_processing.lib
cmake --build native/audio_gateway/build-msvc
ctest --test-dir native/audio_gateway/build-msvc --output-on-failure
~~~

Enable it only with complete EVATAR_FRAMEWORK_NATIVE_CAPTURE_ENDPOINT_ID and
EVATAR_FRAMEWORK_NATIVE_RENDER_ENDPOINT_ID configuration. It never follows the
Windows default device and never acts as an APM passthrough fallback.

## Extension Rules

- Implement ASR, LLM, and TTS through LiveKit Agents contracts or official
  plugins; do not introduce a parallel session/model executor.
- Keep provider SDK imports at provider, worker, or runtime boundaries.
- Project downstream state from versioned SessionEvent records rather than
  reading internal Agent state.
- Keep transport topics, provider endpoints, model names, participant
  identities, and native pipe prefixes configurable.
- Do not put avatar rendering, product UI, character assets, personas, or
  product-specific policy into framework core APIs.

The framework is pre-release. The migration to evatar_framework,
EVATAR_FRAMEWORK_*, protocol v3, and the new topics is intentionally breaking;
no aliases for the former application namespace are provided.
