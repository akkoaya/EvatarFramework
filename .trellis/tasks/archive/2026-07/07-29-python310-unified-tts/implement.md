# Implementation Plan

1. Update project specs to establish the corrected provider/deployment and operations-console
   boundaries before product-code changes.
2. Add provider contracts, static registry, SQLite store, AES-GCM secret store, key lifecycle, masked
   DTOs, and focused unit tests.
3. Add OpenAI-compatible chat/speech/transcription clients and generalized streaming ASR adapter with
   mocked protocol/error/timeout/size-limit tests.
4. Add provider CRUD/default/test and model-test FastAPI routes; preserve existing token/session
   contracts and add API integration tests.
5. Refactor the Agent to resolve selected provider instances per job and compose supported LiveKit
   adapters; add missing/default/decryption/incompatibility tests.
6. Remove model workers, local model engines, model preparation/lock tooling, tracked manifest,
   obsolete extras, model Dockerfiles, and their tests. Preserve ignored artifacts.
7. Simplify Compose and application Dockerfile to LiveKit, Agent, and Web with shared provider data
   and secret-key configuration.
8. Replace the vanilla frontend with React + TypeScript + Vite, React Router, TanStack Query, and
   Lucide. Implement the app shell, typed API client, Overview, and Providers views.
9. Implement Audio Lab, Model Lab, and Session Test with complete loading/empty/success/error,
   cancellation, cleanup, device, streaming, and responsive states.
10. Rewrite README, architecture, migration, `.env.example`, and active specs around external
    providers and the localhost console; remove model startup/preparation instructions.
11. Run backend checks: Ruff, strict mypy, pytest, compileall, import isolation, repository audits,
    and Compose config.
12. Run frontend checks: clean install, lint, type-check, unit tests, production build, and browser
    verification on desktop/mobile for provider forms, secret masking, audio controls, model tests,
    LiveKit cleanup, nonblank rendering, and overlap.
13. Perform final cross-layer review: registry fields -> API DTOs -> React forms; SQLite defaults ->
    Agent resolution; secret schema -> encryption/masking/forms; protocol clients -> model labs;
    deployment/docs -> actual supported services.

## Rollback Points

- Provider contracts/store/secrets can land and test before Agent consumption.
- Agent provider resolution must remain in one commit-sized change so the old hardcoded construction
  can be restored coherently.
- Model deployment removal happens only after remote adapter and tests are green.
- Frontend replacement retains the existing token/session-event contract so it can be rolled back
  independently of provider storage.
