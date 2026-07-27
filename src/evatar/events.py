import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

UserState = Literal["speaking", "listening", "away"]
AgentState = Literal["initializing", "idle", "listening", "thinking", "speaking"]
SESSION_EVENT_TOPIC = "evatar.session.events"


class EventKind(StrEnum):
    SESSION = "session"
    VAD = "vad"
    WAKE = "wake"
    SPEAKER = "speaker"
    TTS = "tts"
    INTERRUPTION = "interruption"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class SessionEvent:
    kind: EventKind
    name: str
    session_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


def encode_session_event(event: SessionEvent) -> str:
    """Encode the stable avatar/telemetry projection for LiveKit data transport."""
    return json.dumps(
        {
            "version": 1,
            "event_id": event.event_id,
            "timestamp": event.timestamp.isoformat(),
            "session_id": event.session_id,
            "kind": event.kind,
            "name": event.name,
            "payload": event.payload,
        },
        separators=(",", ":"),
    )


class AgentSessionEventProjector:
    """Typed, synchronous projection of LiveKit AgentSession callbacks.

    This class deliberately has no queue or lifecycle state. AgentSession remains
    the source of truth and callers may forward these immutable events to avatar
    or telemetry consumers without creating a second conversation executor.
    """

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id

    def wake_detected(self, *, source: str) -> SessionEvent:
        return self._event(EventKind.WAKE, "wake_detected", source=source)

    def user_state_changed(
        self,
        old_state: UserState,
        new_state: UserState,
        *,
        agent_speaking: bool,
    ) -> tuple[SessionEvent, ...]:
        events = [self._event(EventKind.SESSION, "user_state_changed", old_state=old_state, new_state=new_state)]
        if new_state == "speaking":
            events.append(self._event(EventKind.VAD, "speech_started"))
            if agent_speaking:
                events.append(self._event(EventKind.INTERRUPTION, "barge_in"))
        elif old_state == "speaking":
            events.append(self._event(EventKind.VAD, "speech_ended"))
        if new_state == "away":
            events.append(self._event(EventKind.SESSION, "idle_timeout"))
        return tuple(events)

    def agent_state_changed(
        self, old_state: AgentState, new_state: AgentState
    ) -> tuple[SessionEvent, ...]:
        events = [self._event(EventKind.SESSION, "agent_state_changed", old_state=old_state, new_state=new_state)]
        if new_state == "speaking":
            events.append(self._event(EventKind.TTS, "playback_started"))
        elif old_state == "speaking":
            events.append(self._event(EventKind.TTS, "playback_stopped"))
        return tuple(events)

    def speech_created(self, *, source: str, user_initiated: bool) -> SessionEvent:
        return self._event(EventKind.TTS, "speech_created", source=source, user_initiated=user_initiated)

    def closed(self, *, reason: str, error: str | None = None) -> SessionEvent:
        return self._event(EventKind.SESSION, "closed", reason=reason, error=error)

    def error(self, *, source: str, error: str) -> SessionEvent:
        return self._event(EventKind.ERROR, "agent_error", source=source, error=error)

    def _event(self, kind: EventKind, name: str, **payload: object) -> SessionEvent:
        return SessionEvent(kind, name, self.session_id, payload)
