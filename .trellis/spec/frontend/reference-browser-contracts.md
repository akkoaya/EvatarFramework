# Reference Browser Voice Client Contracts

## Scenario: Browser Voice Consumer

### 1. Scope / Trigger

Apply this spec when changing examples/browser-voice-client, token payloads,
LiveKit browser configuration, session-event rendering, reconnect behavior, or
audio input/output selection. The example validates an external framework
consumer and must remain product-neutral.

### 2. Signatures

- Token request: POST /api/token with identity and wake_mode; the response
  includes session_event_topic.
- Wake modes: continuous or wake_each_turn.
- Session event topic: evatar.framework.session.events by default.
- Supported display states: idle, connecting, listening, thinking, speaking,
  interrupted, and error.
- Browser dependency livekit-client is pinned to the qualified server/client
  pair rather than a floating caret range.

### 3. Contracts

- Publish exactly one microphone track after the room connects.
- Request echoCancellation, noiseSuppression, autoGainControl, and one channel.
- Attach subscribed Agent audio, apply the selected sink when setSinkId is
  available, and detach elements on unsubscribe/disconnect.
- Decode only supported versioned session events on the response-provided
  framework topic. Ignore unrelated data messages.
- Reconnect transitions to connecting and returns to listening after success.
- The page may show diagnostic voice states and device controls. It must not
  include avatar rendering, character assets, persona, or product navigation.
- Source lives at examples/browser-voice-client; deployment copies its dist
  output from the same path.

### 4. Validation & Error Matrix

- Token response non-2xx -> show error and restore start controls.
- Microphone denial or capture failure -> disconnect partial room state and
  show the browser error.
- Invalid event JSON/version/shape/topic -> ignore without mutating UI state.
- Remote audio sink selection unsupported -> retain default output.
- Room disconnect -> stop local track, remove audio elements, and return idle.
- Private Docker RTC candidate or incompatible client/server pair -> fix
  deployment/version pin; do not add browser retry hacks.

### 5. Good/Base/Bad Cases

- Good: Chrome permission, processed microphone publication, Agent audio,
  device selection, reconnect, states, and Barge-in work from localhost.
- Base: setSinkId is unavailable and playback uses the browser default device.
- Bad: server-side AEC is added to the already processed browser path.
- Bad: a digital-human product UI is implemented inside the reference example.
- Bad: the client parses internal Agent objects instead of framework events.

### 6. Tests Required

- Run npm ci and npm run build from examples/browser-voice-client.
- Assert exact livekit-client version remains pinned.
- In browser smoke tests, assert permission flow, one published audio track,
  Agent subscription, state-event rendering, reconnect, and cleanup.
- Assert capture constraints enable AEC/NS/AGC.
- Assert unrelated or invalid data messages do not change state.
- Render desktop and mobile layouts without text/control overlap.

### 7. Wrong vs Correct

#### Wrong

~~~javascript
if (topic === "evatar.session.events") renderProductAvatar(payload);
~~~

#### Correct

~~~javascript
if (topic === "evatar.framework.session.events") {
  const event = decodeSessionEvent(payload);
  if (event) reduceDiagnosticState(event);
}
~~~
