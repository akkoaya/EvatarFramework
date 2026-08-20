import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final, Literal
from uuid import uuid4

from .errors import EventContractError

UserState = Literal["speaking", "listening", "away"]
AgentState = Literal["initializing", "idle", "listening", "thinking", "speaking"]
TranscriptRole = Literal["user", "assistant"]
SESSION_EVENT_SCHEMA_VERSION: Final = 1
DEFAULT_SESSION_EVENT_TOPIC: Final = "evatar.framework.session.events"
DEFAULT_SESSION_CONTROL_TOPIC: Final = "evatar.framework.session.control"


class EventKind(StrEnum):
    SESSION = "session"
    VAD = "vad"
    WAKE = "wake"
    SPEAKER = "speaker"
    TRANSCRIPT = "transcript"
    TTS = "tts"
    INTERRUPTION = "interruption"
    METRIC = "metric"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class SessionEvent:
    kind: EventKind
    name: str
    session_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))


def encode_session_event(event: SessionEvent) -> str:
    """Encode the stable downstream-consumer projection for LiveKit data transport."""
    return json.dumps(
        {
            "version": SESSION_EVENT_SCHEMA_VERSION,
            "event_id": event.event_id,
            "timestamp": event.timestamp.isoformat(),
            "session_id": event.session_id,
            "kind": event.kind,
            "name": event.name,
            "payload": dict(event.payload),
        },
        separators=(",", ":"),
    )


def decode_session_event(data: str | bytes) -> SessionEvent:
    """Decode a framework event without importing the runnable Agent service."""
    try:
        raw = json.loads(data)
        if not isinstance(raw, dict):
            raise TypeError("event must be a JSON object")
        if raw.get("version") != SESSION_EVENT_SCHEMA_VERSION:
            raise ValueError("unsupported session event version")
        payload = raw.get("payload")
        if not isinstance(payload, dict):
            raise TypeError("event payload must be a JSON object")
        event_id = raw["event_id"]
        session_id = raw["session_id"]
        name = raw["name"]
        if not all(isinstance(value, str) for value in (event_id, session_id, name)):
            raise TypeError("event identifiers and name must be strings")
        timestamp = datetime.fromisoformat(raw["timestamp"])
        if timestamp.tzinfo is None:
            raise ValueError("event timestamp must include a timezone")
        return SessionEvent(
            kind=EventKind(raw["kind"]),
            name=name,
            session_id=session_id,
            payload=payload,
            event_id=event_id,
            timestamp=timestamp,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise EventContractError("invalid session event", details={"reason": str(exc)}) from exc


class AgentSessionEventProjector:
    """Typed, synchronous projection of LiveKit AgentSession callbacks.

    This class deliberately has no queue or lifecycle state. AgentSession remains
    the source of truth and callers may forward these immutable events to downstream
    consumers without creating a second conversation executor.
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
        correlation_id: str | None = None,
    ) -> tuple[SessionEvent, ...]:
        events = [
            self._event(
                EventKind.SESSION,
                "user_state_changed",
                old_state=old_state,
                new_state=new_state,
                correlation_id=correlation_id,
            )
        ]
        if new_state == "speaking":
            events.append(self._event(EventKind.VAD, "speech_started", correlation_id=correlation_id))
            if agent_speaking:
                events.append(self._event(EventKind.INTERRUPTION, "barge_in", correlation_id=correlation_id))
        elif old_state == "speaking":
            events.append(self._event(EventKind.VAD, "speech_ended", correlation_id=correlation_id))
        if new_state == "away":
            events.append(self._event(EventKind.SESSION, "idle_timeout", correlation_id=correlation_id))
        return tuple(events)

    def agent_state_changed(
        self,
        old_state: AgentState,
        new_state: AgentState,
        *,
        correlation_id: str | None = None,
    ) -> tuple[SessionEvent, ...]:
        events = [
            self._event(
                EventKind.SESSION,
                "agent_state_changed",
                old_state=old_state,
                new_state=new_state,
                correlation_id=correlation_id,
            )
        ]
        if new_state == "speaking":
            events.append(
                self._event(
                    EventKind.TTS, "playback_started", correlation_id=correlation_id
                )
            )
        elif old_state == "speaking":
            events.append(
                self._event(
                    EventKind.TTS, "playback_stopped", correlation_id=correlation_id
                )
            )
        return tuple(events)

    def speech_created(
        self,
        *,
        source: str,
        user_initiated: bool,
        correlation_id: str | None = None,
    ) -> SessionEvent:
        return self._event(
            EventKind.TTS,
            "speech_created",
            source=source,
            user_initiated=user_initiated,
            correlation_id=correlation_id,
        )

    def transcript_partial(
        self,
        text: str,
        *,
        correlation_id: str | None = None,
        language: str | None = None,
        role: TranscriptRole = "user",
    ) -> SessionEvent:
        return self._event(
            EventKind.TRANSCRIPT,
            "transcript_partial",
            text=text,
            correlation_id=correlation_id,
            language=language,
            role=role,
        )

    def transcript_final(
        self,
        text: str,
        *,
        correlation_id: str | None = None,
        language: str | None = None,
        role: TranscriptRole = "user",
    ) -> SessionEvent:
        return self._event(
            EventKind.TRANSCRIPT,
            "transcript_final",
            text=text,
            correlation_id=correlation_id,
            language=language,
            role=role,
        )

    def stage_failed(
        self,
        *,
        stage: str,
        error_code: str,
        retryable: bool,
        correlation_id: str | None = None,
        message: str | None = None,
    ) -> SessionEvent:
        return self._event(
            EventKind.ERROR,
            "stage_failed",
            stage=stage,
            error_code=error_code,
            retryable=retryable,
            correlation_id=correlation_id,
            message=message,
        )

    def speaker_identified(
        self,
        *,
        speaker_id: str,
        score: float,
        source: str,
        correlation_id: str | None = None,
    ) -> SessionEvent:
        return self._event(
            EventKind.SPEAKER,
            "speaker_identified",
            speaker_id=speaker_id,
            score=score,
            source=source,
            correlation_id=correlation_id,
        )

    def pipeline_metric(
        self,
        *,
        component: str,
        duration_ms: float | None = None,
        first_response_ms: float | None = None,
        audio_duration_ms: float | None = None,
        transcription_ms: float | None = None,
        tokens_per_second: float | None = None,
        cancelled: bool | None = None,
        streamed: bool | None = None,
        correlation_id: str | None = None,
    ) -> SessionEvent:
        values: dict[str, object] = {"component": component}
        values.update(
            {
                key: value
                for key, value in {
                    "duration_ms": duration_ms,
                    "first_response_ms": first_response_ms,
                    "audio_duration_ms": audio_duration_ms,
                    "transcription_ms": transcription_ms,
                    "tokens_per_second": tokens_per_second,
                    "cancelled": cancelled,
                    "streamed": streamed,
                    "correlation_id": correlation_id,
                }.items()
                if value is not None
            }
        )
        return self._event(EventKind.METRIC, "pipeline_metric", **values)

    def closed(
        self, *, reason: str, error: str | None = None, outcome: str | None = None
    ) -> SessionEvent:
        return self._event(EventKind.SESSION, "closed", reason=reason, error=error, outcome=outcome)

    def error(self, *, source: str, error: str, recoverable: bool) -> SessionEvent:
        return self._event(
            EventKind.ERROR,
            "agent_error",
            source=source,
            error=error,
            recoverable=recoverable,
        )

    def _event(self, kind: EventKind, name: str, **payload: object) -> SessionEvent:
        return SessionEvent(kind, name, self.session_id, payload)
