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
from evatar_framework.runtime.agent import (
    _llm_chunk_text,
    build_turn_handling_options,
    classify_job_outcome,
    project_conversation_item,
    project_pipeline_metric,
)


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
        source="SherpaOnnxSTT", error="STTError", recoverable=True
    )

    assert event.payload == {
        "source": "SherpaOnnxSTT",
        "error": "STTError",
        "recoverable": True,
    }


def test_turn_defaults_enable_vad_interruptions_and_preemptive_llm() -> None:
    options = build_turn_handling_options()
    assert options["turn_detection"] == "vad"
    assert options["endpointing"] == {"mode": "dynamic", "min_delay": 0.3, "max_delay": 2.0, "alpha": 0.9}
    assert options["interruption"] == {
        "enabled": True,
        "mode": "vad",
        "min_duration": 0.3,
        "min_words": 0,
        "resume_false_interruption": True,
        "false_interruption_timeout": 1.0,
    }
    assert options["preemptive_generation"] == {"enabled": True, "preemptive_tts": False}


def test_livekit_session_connect_options_import_matches_pinned_runtime() -> None:
    pytest.importorskip("livekit.agents")
    from livekit.agents.voice.agent_session import SessionConnectOptions

    options = SessionConnectOptions()
    assert options.stt_conn_options.max_retry >= 0


def test_transcript_events_are_additive_and_correlated() -> None:
    projector = AgentSessionEventProjector("room-1")
    partial = projector.transcript_partial("你好", correlation_id="turn-1", language="zh")
    final = projector.transcript_final("你好。", correlation_id="turn-1", language="zh")
    assert partial.kind is EventKind.TRANSCRIPT
    assert partial.name == "transcript_partial"
    assert final.payload["correlation_id"] == "turn-1"
    assert final.payload["role"] == "user"
    assert decode_session_event(encode_session_event(final)).payload["text"] == "你好。"


def test_assistant_transcript_is_additive_and_keeps_turn_correlation() -> None:
    event = AgentSessionEventProjector("room-1").transcript_final(
        "你好，我是本地助手。", correlation_id="turn-1", role="assistant"
    )

    assert event.payload["role"] == "assistant"
    assert decode_session_event(encode_session_event(event)).payload["correlation_id"] == "turn-1"


def test_assistant_partial_projection_uses_replaceable_cumulative_text() -> None:
    event = AgentSessionEventProjector("room-1").transcript_partial(
        "你好，我是", correlation_id="turn-1", role="assistant"
    )

    assert event.payload["role"] == "assistant"
    assert event.payload["text"] == "你好，我是"
    assert event.payload["correlation_id"] == "turn-1"


def test_llm_chunk_text_ignores_tool_only_chunks() -> None:
    assert _llm_chunk_text("你好") == "你好"
    assert _llm_chunk_text(SimpleNamespace(delta=SimpleNamespace(content="世界"))) == "世界"
    assert _llm_chunk_text(SimpleNamespace(delta=SimpleNamespace(tool_calls=[]))) == ""


def test_conversation_projection_ignores_user_and_empty_items() -> None:
    projector = AgentSessionEventProjector("room-1")
    assert project_conversation_item(projector, SimpleNamespace(role="user", text_content="你好")) is None
    assert project_conversation_item(projector, SimpleNamespace(role="assistant", text_content="  ")) is None
    assistant = project_conversation_item(
        projector,
        SimpleNamespace(role="assistant", text_content="你好，我是 Agent。"),
        correlation_id="turn-1",
    )
    assert assistant is not None
    assert assistant.payload["role"] == "assistant"
    assert assistant.payload["text"] == "你好，我是 Agent。"


def test_stage_failure_is_additive_and_structured() -> None:
    event = AgentSessionEventProjector("room-1").stage_failed(
        stage="tts",
        error_code="upstream_502",
        retryable=True,
        correlation_id="turn-1",
    )
    decoded = decode_session_event(encode_session_event(event))
    assert decoded.kind is EventKind.ERROR
    assert decoded.name == "stage_failed"
    assert decoded.payload["retryable"] is True
    assert decoded.payload["correlation_id"] == "turn-1"


def test_agent_playback_events_preserve_turn_correlation() -> None:
    events = AgentSessionEventProjector("room-1").agent_state_changed(
        "thinking", "speaking", correlation_id="turn-1"
    )
    assert events[0].payload["correlation_id"] == "turn-1"
    assert events[1].name == "playback_started"
    assert events[1].payload["correlation_id"] == "turn-1"


def test_job_outcome_classification_distinguishes_leave_network_and_worker() -> None:
    assert classify_job_outcome("participant_disconnected", None) == "normal_leave"
    assert (
        classify_job_outcome("participant_disconnected", None, "connection_timeout")
        == "network_disconnect"
    )
    assert classify_job_outcome("error", ConnectionError("network reset")) == "network_disconnect"
    assert classify_job_outcome("error", RuntimeError("bug")) == "worker_failure"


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


def test_asr_metric_includes_first_non_empty_transcript_latency() -> None:
    event = project_pipeline_metric(
        AgentSessionEventProjector("room-1"),
        SimpleNamespace(
            type="stt_metrics",
            duration=0.42,
            audio_duration=1.5,
            streamed=True,
            request_id="stt-1",
        ),
        asr_first_response_ms=185.5,
    )

    assert event is not None
    assert event.payload["component"] == "asr"
    assert event.payload["first_response_ms"] == 185.5
