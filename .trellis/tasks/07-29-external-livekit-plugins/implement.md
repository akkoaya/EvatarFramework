# Implementation plan

## 1. Create the plugin repository

- [ ] Create `D:\Project\MyProject\EvatarFramework-plugins`, initialize Git, and add a Python 3.11+
      `src` package using Hatchling.
- [ ] Add only protocol/runtime dependencies (`livekit-agents`, `websockets`, `httpx`) plus isolated
      development dependencies.
- [ ] Add import/dependency tests proving model SDKs and native runtimes are absent.

## 2. Implement and test FunASR STT

- [ ] Implement validated options, official start/end messages, PCM forwarding, concurrent receive,
      event mapping, finite-buffer recognition, authentication, timeout, and cancellation.
- [ ] Use fake WebSocket fixtures to cover online, 2pass correction, empty/malformed responses,
      disconnects, and cancellation.

## 3. Implement and test CosyVoice2 TTS

- [ ] Implement mode-specific validation and multipart payload construction.
- [ ] Implement bounded prompt-audio retrieval and incremental raw-PCM response emission.
- [ ] Use mock HTTP transports to cover every mode, chunking, limits, redirects, HTTP failures,
      timeout, malformed audio, and cancellation.

## 4. Integrate through the EvatarFramework facade

- [ ] Load `trellis-before-dev` and backend specs before product edits.
- [ ] Add static adapter schemas and conditional validation without dynamic module loading.
- [ ] Extend private runtime resolution with optional plugin imports and compatibility branches.
- [ ] Extend provider diagnostics for FunASR and CosyVoice2 while returning framework-owned DTOs.
- [ ] Preserve top-level import isolation and existing provider behavior with focused tests.

## 5. Documentation and verification

- [ ] Document the separate upstream services, editable plugin install, provider configuration, and
      EvatarFramework-only application workflow.
- [ ] Run plugin: Ruff, strict mypy, pytest, compileall, and dependency inspection.
- [ ] Run framework: Ruff, strict mypy, pytest, compileall, frontend lint/typecheck/tests/build, and
      Compose validation.
- [ ] Run `trellis-check`, update the backend contract spec, review both diffs, and commit each Git
      repository independently.

## Risky Files And Rollback Points

- `src/evatar_framework/providers/registry.py` and `service.py`: schema/validation regressions affect
  all provider CRUD; run provider tests immediately after changes.
- `src/evatar_framework/integrations/livekit/providers.py`: resolution regressions block all Agent
  jobs; preserve OpenAI and legacy streaming branches in tests.
- `src/evatar_framework/runtime/provider_api.py`: diagnostic dispatch can leak credentials or bypass
  bounds; assert response DTOs and failure paths.
- Commit the plugin repository before the main integration so the framework dependency target is
  reproducible and the main commit can be reverted independently.
