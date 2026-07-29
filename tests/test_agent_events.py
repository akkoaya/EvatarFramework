import json

import pytest

from evatar_framework.core.errors import EventContractError
from evatar_framework.core.events import (
    DEFAULT_SESSION_EVENT_TOPIC,
    AgentSessionEventProjector,
    EventKind,
    decode_session_event,
    encode_session_event,
)
from evatar_framework.providers.wakeword.openwakeword import WakeDetector


def test_wake_detector_threshold() -> None:
    detector = WakeDetector("wake", 0.7)
    assert detector.accept_score(0.69) is None
    assert detector.accept_score(0.7) is not None


def test_projector_maps_agent_session_states_without_owning_state() -> None:
    projector = AgentSessionEventProjector("room-1")

    user_events = projector.user_state_changed(
        "listening", "speaking", agent_speaking=True
    )
    assert [(event.kind, event.name) for event in user_events] == [
        (EventKind.SESSION, "user_state_changed"),
        (EventKind.VAD, "speech_started"),
        (EventKind.INTERRUPTION, "barge_in"),
    ]

    agent_events = projector.agent_state_changed("speaking", "listening")
    assert agent_events[-1].name == "playback_stopped"


def test_projector_maps_livekit_away_to_idle_timeout() -> None:
    projector = AgentSessionEventProjector("room-1")
    events = projector.user_state_changed("listening", "away", agent_speaking=False)
    assert events[-1].name == "idle_timeout"


def test_projected_event_has_stable_livekit_data_contract() -> None:
    event = AgentSessionEventProjector("room-1").wake_detected(source="browser")
    payload = json.loads(encode_session_event(event))

    assert DEFAULT_SESSION_EVENT_TOPIC == "evatar.framework.session.events"
    assert payload == {
        "version": 1,
        "event_id": event.event_id,
        "timestamp": event.timestamp.isoformat(),
        "session_id": "room-1",
        "kind": "wake",
        "name": "wake_detected",
        "payload": {"source": "browser"},
    }

    decoded = decode_session_event(encode_session_event(event))
    assert decoded == event
    with pytest.raises(TypeError):
        decoded.payload["source"] = "mutated"  # type: ignore[index]


def test_session_event_decoder_rejects_unknown_versions() -> None:
    with pytest.raises(EventContractError):
        decode_session_event('{"version":2}')
