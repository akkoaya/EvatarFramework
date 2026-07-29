# Technical Design

## Architectural Position

EvatarFramework is a LiveKit-native interaction framework. It standardizes the boundaries around
LiveKit Agents and local or remote model providers; it does not hide LiveKit behind a generic RTC
abstraction. Downstream applications use the SDK contracts and event stream while retaining full
ownership of product UX, avatars, characters, and business behavior.

## Target Repository Shape

```text
src/evatar_framework/
  __init__.py               # Deliberate public exports only
  core/
    audio.py                # Transport-neutral audio contracts
    events.py               # Versioned interaction events and codec
    errors.py               # Framework error taxonomy
    config.py               # Shared settings primitives
  integrations/
    livekit/                # AgentSession composition and LiveKit transports
    native_audio/           # Python side of the optional native adapter
  providers/
    asr/                    # Paraformer adapter and worker protocol client
    llm/                    # OpenAI-compatible reference configuration
    tts/                    # CosyVoice/OpenAI-compatible adapters
    wakeword/
    speaker/
    memory/
  runtime/
    agent.py                # Reference Agent worker entry point
    web.py                  # Reference token/health API
  workers/
    paraformer.py
    cosyvoice.py
  tooling/
    models.py
    acoustic.py
    native_soak.py
examples/
  browser-voice-client/
native/audio_gateway/
deploy/
tests/
```

This is a target ownership map, not a requirement to split every existing file immediately. Moves
must follow dependency direction and keep each intermediate commit testable.

## Dependency Rules

```text
core
  ^
  |-- providers
  |-- integrations/livekit
  |-- integrations/native_audio
          ^
          |-- runtime
          |-- workers
          |-- examples and deployment
```

- `core` imports only the Python standard library and lightweight declared core dependencies.
- Providers and integrations may import `core`; `core` never imports them.
- Runtime entry points compose integrations and providers but expose no new domain contracts.
- Workers expose narrow network protocols and must not import the Agent runtime.
- Examples consume public contracts and APIs in the same way an external product would.
- Native C++ code shares protocol values through its own versioned contract, not Python imports.

## Public Surface

The top-level package exports stable contract types and version information. LiveKit-specific and
provider-specific APIs use explicit submodule imports. A public API document classifies symbols as:

- stable core contract;
- supported integration API;
- reference provider API;
- internal implementation detail.

No wildcard re-export of workers, FastAPI apps, deployment helpers, or optional heavy dependencies is
allowed.

## Event Contract

Rename the topic to `evatar.framework.session.events`, make it configurable, and preserve an explicit
schema version. Replace avatar-specific wording with downstream-consumer terminology. The event
taxonomy supports:

- session lifecycle and state;
- user and agent speech state;
- wake and sleep transitions;
- speaker identity or anonymous speaker labels;
- optional transcript partial/final events when privacy configuration permits them;
- TTS synthesis timing and playback progress;
- interruption/cancellation;
- structured component errors.

Events are projections only. LiveKit AgentSession remains authoritative. Consumers may animate an
avatar, collect telemetry, or render another UI without influencing the session state machine unless
they invoke an explicit command API.

## Configuration

All settings move to `EVATAR_FRAMEWORK_`. Configuration is grouped by capability instead of product:

- runtime and logging;
- LiveKit connection and room behavior;
- ASR, LLM, TTS, wake, speaker, and memory providers;
- reference web service;
- optional native audio.

Reference defaults may select the current local stack, but every provider endpoint/model is
configurable. Public topics, participant identities, and native pipe prefixes must not be hard-coded
outside settings defaults.

## Reference Runtime Versus Product

The reference runtime proves framework composition and provides local development entry points. It
may include a neutral default Agent instruction, but no Evatar persona. The reference browser client
is a diagnostic/example application and may display connection/listening/thinking/speaking/error
states. It contains no avatar renderer or product navigation.

The future Evatar repository will depend on `evatar-framework`, provide its own browser application,
subscribe to framework events, select providers, and own all character and rendering policy.

## Native Boundary

Native Gateway is an optional endpoint adapter. Rename C++ namespace/include paths, C ABI symbols,
GN/CMake targets, schemas, executable identity, protocol docs, and default pipe prefix consistently.
The protocol version increments because pipe names and public symbols change. Native audio remains
off unless explicitly configured and healthy.

## Migration Strategy

1. Checkpoint the verified current deployment state.
2. Introduce the new package tree and public contracts.
3. Move imports and modules by layer, keeping tests green.
4. Rename external configuration and transport identifiers in one coordinated change.
5. Migrate native names and build contracts.
6. Reclassify the browser as an example and deployment stack as reference profiles.
7. Remove the old package/name after repository-wide searches prove no stale public references.
8. Commit the code migration.
9. Rename the physical directory from its parent and rerun path-sensitive smoke checks.

No compatibility package or dual environment-variable lookup is introduced. Git history provides
rollback. The pre-rename checkpoint preserves the currently working deployment if migration fails.

## Verification Strategy

- Import-isolation tests inspect `sys.modules` after importing core contracts.
- Repository naming audits distinguish intentional historical Trellis records from active product
  files.
- Existing unit and integration tests move with imports and remain behaviorally equivalent.
- Event codec tests validate the new topic, version, payload privacy, and standalone decoding.
- Compose and Docker commands are rendered and inspected after entry-point changes.
- CMake/CTest validates renamed native targets and protocol behavior where the Windows toolchain is
  available.
- The final directory rename is verified with Git status, Python tests, browser build, and at least
  one local service import from the new absolute path.

## Trade-offs

- A single distribution is less isolated than multiple packages but is simpler while the public API
  is still forming. Optional extras and import rules provide sufficient separation for now.
- A breaking rename is disruptive locally but avoids maintaining two namespaces before release.
- Retaining reference workers makes the repository larger than a pure SDK, but provides executable
  examples and contract tests needed by downstream applications.
