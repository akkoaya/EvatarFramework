# Fix reused LiveKit session agent dispatch

## Goal

Ensure every browser session test receives a live Agent job so published microphone audio reaches VAD, ASR, LLM, and TTS instead of remaining in a reused room with no Agent participant. The page must distinguish microphone publication from full voice-pipeline readiness.

## Background

- `/session` currently issues every browser token for the fixed `Settings.livekit_room` through `create_room_token()` (`src/evatar_framework/integrations/livekit/tokens.py`).
- LiveKit room jobs are dispatched when a room is first created. A room kept alive by a stale browser participant can outlive its Agent job, and later browser joins do not create a replacement room job.
- Runtime inspection confirmed browser microphone RTP was published without loss and `wake_mode=disabled` was present, while the room had no `agent-*` participant and the UI showed `LISTENING / 麦克风已发布`.
- The wake gate already passes frames unchanged in disabled mode; wake detection is not the failing boundary.

## Requirements

- R1: Each browser token request must target a fresh, collision-resistant room derived from the configured room prefix. The token grant and returned `room` value must use the same generated room name.
- R2: Native-client token behavior and the configured base room value must remain compatible; unique rooms are scoped to browser session tests.
- R3: The session UI must expose a waiting state after the microphone is published and only report listening/ready after an Agent participant is present.
- R4: If no Agent appears within a bounded interval, the UI must disconnect cleanly and show an actionable error instead of waiting forever.
- R5: Existing wake-mode and wake-word token attributes, audio capture options, session-event topic, provider configuration, and event decoding contracts must remain unchanged.
- R6: Tests must cover unique browser room allocation, agreement between the JWT room grant and API response, preserved wake attributes, and the frontend Agent-readiness predicate/state behavior.

## Acceptance Criteria

- [x] Two consecutive `/api/token` requests return distinct room names sharing the configured room prefix.
- [x] Each JWT room grant equals the `room` returned alongside that token.
- [ ] Starting `/session` in `disabled` wake mode publishes one microphone track, waits for an Agent participant, and then reaches the listening state.
- [ ] A missing Agent produces a visible timeout error and releases the microphone/LiveKit connection.
- [ ] Speaking after readiness produces at least one projected session event or pipeline metric when the configured providers are available.
- [x] Existing backend and browser unit tests pass, including disabled-mode wake-gate coverage.

## Out of Scope

- Changing wake-word detection, VAD thresholds, ASR/LLM/TTS provider protocols, or LiveKit server deployment configuration.
- Automatically deleting arbitrary pre-existing LiveKit rooms.
- Redesigning the native audio appliance session lifecycle.

## Risks and Deferred Items

- Full speech-response verification depends on the locally configured providers; deterministic unit tests will validate the dispatch/readiness contracts, while browser smoke testing verifies Agent presence and event flow.
- Stale rooms created by the old implementation may remain until participants leave or LiveKit is restarted, but new browser sessions will no longer reuse them.

## Artifact Status

This is a lightweight, bounded bug fix. The PRD is sufficient; no separate design or implementation artifact is required.
