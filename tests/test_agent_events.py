import json
from types import SimpleNamespace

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
from evatar_framework.runtime.agent import project_pipeline_metric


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


def test_agent_error_preserves_recoverability() -> None:
    event = AgentSessionEventProjector("room-1").error(
        source="FunASRSTT", error="STTError", recoverable=True
    )

    assert event.payload == {
        "source": "FunASRSTT",
        "error": "STTError",
        "recoverable": True,
    }


@pytest.mark.parametrize(
    ("metrics", "component", "expected"),
    [
        (
            SimpleNamespace(
                type="stt_metrics",
                duration=0.42,
                audio_duration=1.5,
                streamed=True,
                request_id="stt-1",
            ),
            "asr",
            {"duration_ms": 420.0, "audio_duration_ms": 1500.0},
        ),
        (
            SimpleNamespace(
                type="llm_metrics",
                duration=1.2,
                ttft=0.18,
                tokens_per_second=21.5,
                cancelled=False,
                speech_id="speech-1",
            ),
            "llm",
            {"duration_ms": 1200.0, "first_response_ms": 180.0},
        ),
        (
            SimpleNamespace(
                type="tts_metrics",
                duration=0.8,
                ttfb=0.25,
                audio_duration=2.1,
                cancelled=False,
                streamed=False,
                speech_id="speech-1",
            ),
            "tts",
            {"duration_ms": 800.0, "first_response_ms": 250.0},
        ),
        (
            SimpleNamespace(
                type="eou_metrics",
                end_of_utterance_delay=0.31,
                transcription_delay=0.22,
                speech_id="speech-1",
            ),
            "eou",
            {"duration_ms": 310.0, "transcription_ms": 220.0},
        ),
    ],
)
def test_livekit_metrics_are_projected_to_framework_events(
    metrics: SimpleNamespace, component: str, expected: dict[str, float]
) -> None:
    event = project_pipeline_metric(AgentSessionEventProjector("room-1"), metrics)

    assert event is not None
    assert event.kind is EventKind.METRIC
    assert event.name == "pipeline_metric"
    assert event.payload["component"] == component
    assert event.payload.items() >= expected.items()


def test_unknown_livekit_metric_is_not_projected() -> None:
    assert (
        project_pipeline_metric(
            AgentSessionEventProjector("room-1"), SimpleNamespace(type="vad_metrics")
        )
        is None
    )
