import asyncio
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from evatar_framework.benchmark.fixtures import AsrFixture, FixtureManifest, write_sine_fixture
from evatar_framework.benchmark.runners.session import (
    collect_session_metrics,
    run_session_benchmark,
)
from evatar_framework.core.config import Settings
from evatar_framework.core.events import AgentSessionEventProjector, SessionEvent


def _session_events() -> list[SessionEvent]:
    projector = AgentSessionEventProjector("benchmark-room")
    events = [
        projector.user_state_changed("listening", "speaking", agent_speaking=False)[1],
        projector.user_state_changed("speaking", "listening", agent_speaking=False)[1],
        projector.pipeline_metric(component="asr", first_response_ms=320.0),
        projector.pipeline_metric(component="llm", first_response_ms=410.0),
        projector.pipeline_metric(component="tts", first_response_ms=610.0),
        projector.transcript_final("你好", role="user"),
        projector.transcript_final("你好，我是本地助手。", role="assistant"),
        projector.agent_state_changed("thinking", "speaking")[1],
    ]
    events[-1] = replace(
        events[-1], timestamp=events[-1].timestamp + timedelta(seconds=2)
    )
    return events


def test_collect_session_metrics_from_projected_events() -> None:
    metrics = collect_session_metrics(_session_events())
    assert metrics.asr_first_response_ms == 320.0
    assert metrics.llm_first_response_ms == 410.0
    assert metrics.tts_first_response_ms == 610.0
    assert metrics.end_to_end_ms is not None and metrics.end_to_end_ms > 0
    assert metrics.asr_final_text == "你好"
    assert metrics.llm_text == "你好，我是本地助手。"
    assert metrics.ok is True


def test_collect_session_metrics_reports_missing_signals() -> None:
    projector = AgentSessionEventProjector("room")
    metrics = collect_session_metrics(
        [projector.pipeline_metric(component="asr", first_response_ms=100.0)]
    )
    assert metrics.ok is False
    assert metrics.error == "missing session signals"


class FakeDriver:
    def __init__(self, events: list[SessionEvent]) -> None:
        self.events = events

    async def run_once(self, wav_path: Path, timeout_seconds: float) -> list[SessionEvent]:
        return self.events


def test_session_benchmark_with_fake_driver(tmp_path: Path) -> None:
    wav = tmp_path / "zh.wav"
    write_sine_fixture(wav)
    manifest = FixtureManifest(
        asr=(AsrFixture("zh", str(wav), "你好"),),
        llm_prompts=(),
        tts_sentences=(),
    )
    run, samples = asyncio.run(
        run_session_benchmark(
            Settings(data_dir=tmp_path),
            manifest,
            repeat=1,
            driver=FakeDriver(_session_events()),
        )
    )
    assert run.track == "session"
    assert run.status == "completed"
    assert set(run.stages) == {"asr", "llm", "tts", "end_to_end"}
    assert all(summary.ok == 1 for summary in run.stages.values())
    assert {sample.stage for sample in samples} == {"asr", "llm", "tts", "end_to_end"}
