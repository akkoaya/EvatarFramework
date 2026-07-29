# Implementation Plan

## Delivery Order

1. **Protect the current baseline**
   - Review the dirty worktree and separate generated/runtime artifacts from source changes.
   - Run the current Python, browser, and Compose quality gates.
   - Commit the verified deployment revision as a checkpoint without including model weights, caches,
     secrets, or runtime data.

2. **Establish the new public package**
   - Create `src/evatar_framework` with deliberate top-level exports and version metadata.
   - Establish `core`, `integrations`, `providers`, `runtime`, `workers`, and `tooling` ownership.
   - Move core audio, event, error, and lightweight configuration contracts first.
   - Add import-isolation and public-surface tests.

3. **Migrate Python modules by dependency direction**
   - Move provider-neutral persistence and wake/session contracts.
   - Move LiveKit, native-audio Python integration, providers, workers, and runtime entry points.
   - Update all tests, Docker commands, module invocations, and package metadata.
   - Remove `src/evatar` only after repository-wide imports use `evatar_framework`.

4. **Rename external contracts**
   - Replace the environment prefix with `EVATAR_FRAMEWORK_`.
   - Make LiveKit data topics, participant identities, and native channels setting-owned.
   - Move the default session topic to `evatar.framework.session.events`.
   - Update event language from avatar-specific to downstream-consumer terminology.
   - Increment affected protocol/schema versions and update contract tests together.

5. **Migrate optional native audio**
   - Rename C++ namespaces, include paths, C ABI symbols, build targets, schemas, executable identity,
     pipe defaults, and documentation.
   - Keep WebRTC APM pinning and fail-closed behavior unchanged.
   - Run CMake/CTest where the configured Windows toolchain is available.

6. **Reclassify reference applications and deployments**
   - Move `web` to `examples/browser-voice-client` or an equivalent clearly named example path.
   - Preserve its LiveKit audio and state-validation behavior with neutral framework branding.
   - Label Agent, token API, Paraformer, Qwen/Ollama or vLLM, and CosyVoice2 deployments as reference
     services/profiles.
   - Remove the unused PyCharm `main.py` sample.

7. **Rewrite documentation and specs**
   - Replace the README with framework purpose, architecture, installation, public API, extension
     points, reference stack, and downstream Evatar integration guidance.
   - Add an architecture/boundaries document and migration notes.
   - Update active Trellis specs to use the new namespace and framework boundary; leave archived
     historical task records intact unless they are runtime inputs.

8. **Run migration audits and full verification**
   - Search active source/config/docs for stale `evatar`, `EVATAR_`, old topics, namespaces, pipes,
     and build targets.
   - Classify intentional references in Git/Trellis history separately from active contracts.
   - Run all quality gates and real local service smoke checks available on the machine.

9. **Commit and rename the physical repository directory**
   - Commit the framework migration while still in the original path.
   - Stop workspace-bound development services that hold path references.
   - From `D:\Project\MyProject`, rename `Evatar` to `EvatarFramework` without recreating `.git`.
   - Reopen/verify the repository at the new path and rerun path-sensitive checks.

## Validation Commands

```powershell
python -m ruff check src tests
python -m mypy src
python -m pytest -q
python -m compileall src tests
npm --prefix examples/browser-voice-client run build
docker compose -f deploy/livekit/docker-compose.yml config
git status --short
rg -n "from evatar|import evatar|EVATAR_|evatar\.session\.events|namespace evatar" `
  src tests native deploy examples README.md pyproject.toml .env.example
```

When MSVC/WebRTC artifacts are configured:

```powershell
cmake -S native/audio_gateway -B native/audio_gateway/build-msvc
cmake --build native/audio_gateway/build-msvc
ctest --test-dir native/audio_gateway/build-msvc --output-on-failure
```

## Review Gates

- Core import isolation is proven, not inferred from optional dependency declarations.
- LiveKit AgentSession remains the only owner of turn state, history, playback, and Barge-in.
- Public contract names are framework-oriented and contain no digital-human product policy.
- Model-specific code stays behind provider/worker boundaries.
- The reference browser remains functional but is not presented as a product UI.
- No compatibility shim, duplicate environment lookup, or dual event publishing is added.
- Model artifacts, `.env`, local data, caches, and user changes are not staged accidentally.
- Physical directory rename happens only after a clean migration commit and service shutdown.

## Rollback Points

- The baseline checkpoint commit restores the currently verified voice deployment.
- The migration commit is separate from the physical directory rename.
- Package moves are performed in dependency order so each stage can be reviewed with Git.
- If native renaming blocks the main Python migration, retain the native directory disabled and finish
  its symbol migration before declaring the framework task complete; do not add old-name aliases.

## Deferred Follow-up

- Split core, LiveKit integration, providers, and workers into independently published distributions
  after real external consumers demonstrate the need.
- Build the standalone `Evatar` repository and digital-human frontend against a pinned framework
  release.
- Add a production control plane or provider registry UI.
- Publish `evatar-framework` to PyPI and establish semantic-versioning guarantees.
