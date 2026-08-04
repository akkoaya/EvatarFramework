import json

from evatar_framework.runtime.telemetry import SessionTelemetry


def test_session_telemetry_is_sanitized_and_flushes_on_close(tmp_path) -> None:
    report = tmp_path / "voice.jsonl"
    telemetry = SessionTelemetry(report)
    telemetry.record(
        session_id="room-1",
        stage="asr",
        outcome="completed",
        correlation_id="turn-1",
        duration_ms=120,
        transcript="sensitive transcript",
        audio=b"sensitive audio",
    )
    telemetry.close()

    record = json.loads(report.read_text(encoding="utf-8"))
    assert record["correlation_id"] == "turn-1"
    assert record["duration_ms"] == 120
    assert "transcript" not in record
    assert "audio" not in record
