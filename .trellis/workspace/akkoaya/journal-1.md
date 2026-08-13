# Journal - akkoaya (Part 1)

> AI development session journal
> Started: 2026-07-24

---


## Session 1: EvatarFramework repository redesign

**Date**: 2026-07-29
**Task**: EvatarFramework repository redesign
**Branch**: `main`

### Summary

Renamed the repository into a reusable LiveKit-native EvatarFramework SDK and reference runtime, migrated Python/native/browser/deployment contracts, added architecture documentation, and verified Python, browser, Compose, and MSVC native tests from the new path.

### Main Changes

- Detailed change bullets were not supplied; see the summary above.

### Git Commits

| Hash | Message |
|------|---------|
| `75dabb5` | (see git log) |

### Testing

- Validation was not recorded for this session.

### Status

[OK] **Completed**

### Next Steps

- None - task complete


## Session 2: Remote provider integrations and operations console

**Date**: 2026-07-29
**Task**: Remote provider integrations and operations console
**Branch**: `main`

### Summary

Refocused EvatarFramework on encrypted URL-based ASR/LLM/TTS providers, rebuilt the React operations console and diagnostic labs, removed bundled model deployment, and updated runtime/deployment/spec documentation. Verified backend and frontend quality gates plus desktop/mobile rendering.

### Main Changes

- Detailed change bullets were not supplied; see the summary above.

### Git Commits

| Hash | Message |
|------|---------|
| `ba22313` | (see git log) |
| `9c03b14` | (see git log) |
| `52235b5` | (see git log) |
| `3e0b2ce` | (see git log) |

### Testing

- Validation was not recorded for this session.

### Status

[OK] **Completed**

### Next Steps

- None - task complete


## Session 3: External LiveKit voice plugins

**Date**: 2026-07-29
**Task**: External LiveKit voice plugins
**Branch**: `main`

### Summary

Created the separate EvatarFramework-plugins repository with remote FunASR STT and CosyVoice2 TTS adapters, integrated static EvatarFramework provider configuration and private runtime resolution, added bounded diagnostics and documentation, and verified both repositories.

### Main Changes

- Detailed change bullets were not supplied; see the summary above.

### Git Commits

| Hash | Message |
|------|---------|
| `36ffcc7` | (see git log) |
| `b0492f1` | (see git log) |

### Testing

- Validation was not recorded for this session.

### Status

[OK] **Completed**

### Next Steps

- None - task complete


## Session 4: Finalize edge voice pipeline and local plugin adapters

**Date**: 2026-08-04
**Task**: Finalize edge voice pipeline and local plugin adapters
**Branch**: `main`

### Summary

Rewrote EvatarFramework README with current LiveKit Agent architecture, edge deployment boundaries, provider setup, and acknowledgements. Committed framework stabilization and frontend/backend contracts in f53aaa0. Committed EvatarFramework-plugins migration from FunASR/CosyVoice2 to in-process sherpa-onnx streaming STT, MeloTTS VITS, optional Piper, bilingual contracts, and tests in 8750f4f. Validation: framework 99 passed, 1 skipped; plugins 22 passed; Ruff and strict mypy passed for both packages. Archived 07-31-mature-livekit-voice-pipeline; uv.lock remains intentionally uncommitted in the plugins repository.

### Main Changes

- Detailed change bullets were not supplied; see the summary above.

### Git Commits

| Hash | Message |
|------|---------|
| `f53aaa0` | (see git log) |
| `8750f4f` | (see git log) |

### Testing

- Validation was not recorded for this session.

### Status

[OK] **Completed**

### Next Steps

- None - task complete


## Session 5: Rewrite README and clarify latency semantics

**Date**: 2026-08-13
**Task**: Rewrite README and clarify latency semantics
**Branch**: `main`

### Summary

重写 EvatarFramework README 为中文主文档并新增英文版与 docs 文档；明确 ASR 首字延迟、LLM TTFT、TTS TTFB 等首响应延迟口径；补充 Apache-2.0 LICENSE。EvatarFramework-plugins 同步更新中英文 README 与协议/最佳实践文档，统一延迟语义。框架 pytest 99 passed, plugins pytest 22 passed, ruff 与 git diff --check 通过。

### Main Changes

- Detailed change bullets were not supplied; see the summary above.

### Git Commits

| Hash | Message |
|------|---------|
| `dfcd452` | (see git log) |
| `0f5e2a8` | (see git log) |

### Testing

- Validation was not recorded for this session.

### Status

[OK] **Completed**

### Next Steps

- None - task complete
