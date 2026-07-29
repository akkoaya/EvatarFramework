# EvatarFramework Repository Redesign

## Goal

Turn the current Evatar voice application repository into `EvatarFramework`, a reusable,
LiveKit-native interaction framework. A future standalone `Evatar` digital-human product must be
able to consume the framework without the framework owning avatar rendering, product UI, character
assets, or business-specific behavior.

## Product Value

- Reuse one tested real-time voice foundation across digital humans and other interactive systems.
- Keep LiveKit Agents as the authoritative session runtime instead of rebuilding media and turn
  orchestration.
- Allow ASR, LLM, TTS, wake-word, speaker, and memory implementations to be replaced independently.
- Give downstream products stable, versioned interaction events without exposing internal runtime
  state or model-specific payloads.

## Confirmed Decisions

- The public product name is `EvatarFramework`.
- The Python distribution is `evatar-framework` and the import package is `evatar_framework`.
- The framework is LiveKit-native and model-provider-agnostic. LiveKit Agents is not abstracted into
  a replaceable conversation engine.
- The repository delivers both an installable Python SDK and a runnable reference stack.
- This is a breaking pre-release migration. No compatibility aliases for `evatar`, `EVATAR_*`, old
  event topics, C++ namespaces, or named pipes are required.
- The environment-variable prefix is `EVATAR_FRAMEWORK_`.
- The default session event topic is `evatar.framework.session.events` and remains configurable.
- Paraformer, Qwen/Ollama or vLLM, and CosyVoice2 remain reference providers, not core dependencies.
- The browser is a reference voice client, not the Evatar digital-human product.
- Native Gateway remains an optional, disabled adapter.
- The physical repository directory is renamed from `Evatar` to `EvatarFramework` only after code,
  tests, documentation, and Git checkpoints are complete.

## Requirements

### Framework boundary

- The core package must own stable contracts for audio, session events, errors, configuration
  boundaries, and provider capabilities.
- LiveKit integration must own `AgentSession` creation, media/session lifecycle integration, and
  projection of framework events. Application code must not add a second turn state machine.
- Provider modules must isolate ASR, LLM, TTS, wake word, speaker identity, and memory integrations.
- Runtime service entry points may compose the core, LiveKit integration, and providers, but core
  modules must not import model workers, web applications, deployment code, or native audio code.
- Product concepts such as avatar models, facial animation, character skins, personas, product
  navigation, and product-specific prompts must not appear in framework core APIs.

### Public naming and package migration

- Rename `src/evatar` to `src/evatar_framework` and update every import, module entry point, wheel
  package declaration, test, Docker command, and documentation example.
- Rename public exception types, log fields, CLI descriptions, C++ namespaces/include directories,
  C ABI symbols, GN/CMake targets, named-pipe defaults, and protocol documentation where they expose
  the old application namespace.
- Replace `EVATAR_*` settings with `EVATAR_FRAMEWORK_*` consistently across Python, Compose,
  Dockerfiles, Windows deployment material, examples, and documentation.
- Rename the physical project directory last. The rename must preserve `.git`, ignored local model
  artifacts, data, and uncommitted user-owned files.

### Public API and events

- Define an explicit public API surface; internal modules must not become accidental SDK contracts.
- Framework events must remain immutable, versioned, serializable, and free of raw audio and full
  transcripts by default.
- Events must cover session state, user speech state, agent speech state, wake, speaker identity,
  optional transcript deltas, TTS timing/playback progress, interruption, and structured errors.
- LiveKit transport topics and native control channels must be configurable while retaining stable
  defaults.
- Downstream consumers must be able to decode events without importing the runnable Agent service.

### Reference providers and services

- Existing Streaming Paraformer, OpenAI-compatible LLM, CosyVoice2, Silero, openWakeWord,
  ECAPA/FAISS, and memory implementations remain available behind provider/integration boundaries.
- Heavy or hardware-specific dependencies remain optional extras. Importing framework core must not
  require LiveKit, PyTorch, FAISS, sherpa-onnx, CosyVoice, CUDA, FastAPI, or native binaries.
- Model preparation and worker entry points are clearly labeled reference tooling and remain usable
  after the rename.
- Deployment profiles demonstrate one local stack but do not claim that the selected models are
  mandatory framework components.

### Reference applications

- Move or redefine the current browser page as a reference browser voice client.
- The reference client must continue to prove microphone permission, browser AEC/NS/AGC, LiveKit
  publication/subscription, output-device selection, state events, reconnect, and Barge-in.
- The repository must not contain the future Evatar digital-human product UI. A small neutral test
  interface is sufficient.
- Token/API endpoints exist to support examples and local deployment; they are not a framework
  administration product.

### Migration safety and documentation

- Preserve all current user changes and model artifacts throughout the migration.
- Create a checkpoint commit for the currently verified deployment revision before the broad rename.
- Document the architecture, public/private boundaries, extension points, optional components,
  reference topology, and downstream-consumer integration flow.
- Remove obsolete PyCharm sample entry points and application-specific language that no longer
  matches the repository role.

## Acceptance Criteria

- [ ] Repository, distribution, import package, configuration prefix, event topic, native namespace,
      build targets, and documentation consistently use `EvatarFramework` naming.
- [ ] `import evatar_framework` succeeds with only core dependencies installed.
- [ ] Importing core contracts does not import LiveKit, model runtimes, FastAPI, FAISS, PyTorch, or
      native modules.
- [ ] Public API documentation identifies supported imports and treats all other modules as internal.
- [ ] LiveKit `AgentSession` remains the sole turn/session executor in the reference runtime.
- [ ] Existing browser voice behavior and local ASR/LLM/TTS integrations still pass their contract
      and integration tests after migration.
- [ ] Session events use the new configurable topic and can be decoded by a standalone consumer.
- [ ] Paraformer, Qwen/Ollama or vLLM, and CosyVoice2 are documented and packaged as replaceable
      reference providers.
- [ ] Native Gateway builds with the new namespace and defaults, remains disabled by default, and
      retains protocol tests.
- [ ] The browser artifact is clearly labeled as a reference voice client and contains no Evatar
      digital-human product implementation.
- [ ] Python lint, strict type checking, tests, compile checks, browser build, Compose validation, and
      native contract tests pass.
- [ ] The Git repository and local ignored assets remain intact after the final directory rename to
      `D:\Project\MyProject\EvatarFramework`.

## Out of Scope

- Building the standalone Evatar digital-human product.
- Live2D, 3D rendering, lip sync, visemes, facial animation, character assets, or scene composition.
- A production administration console, multi-tenant control plane, billing, or user management.
- Replacing LiveKit Agents with a framework-neutral conversation engine.
- Maintaining compatibility shims for pre-release Evatar names.
- Adding new models or changing the currently working model deployment solely for this migration.
- Publishing the package to PyPI in this task.

## Risks And Deferred Items

- The worktree contains a large verified but uncommitted deployment revision; it must be checkpointed
  before mechanical renaming begins.
- Renaming the active Windows workspace directory can invalidate terminal and editor paths, so it is
  the final migration operation and must be verified from the parent directory.
- Native C++ public symbols and named pipes are breaking contracts even though there are no known
  production consumers; all Python/native protocol tests must migrate together.
- A future multi-package split may be useful, but the first redesign stays a single distribution to
  avoid packaging complexity before real external consumers exist.
