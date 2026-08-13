from pathlib import Path

from evatar_framework.benchmark.hardware import HardwareProfile
from evatar_framework.benchmark.report import (
    RunDocument,
    SampleRecord,
    list_runs,
    load_run_document,
    summarize_samples,
    write_run,
)


def _document(tmp_path: Path, run_id: str = "abc-123") -> RunDocument:
    return RunDocument(
        schema_version=1,
        run_id=run_id,
        created_at="2026-08-13T00:00:00+00:00",
        track="stage",
        repeat=2,
        status="completed",
        hardware=HardwareProfile(
            platform="test",
            cpu="test",
            cores=1,
            memory_gb=None,
            gpu=None,
            python="3.11",
            framework="0.1.0",
            providers={"asr": "x", "llm": "y", "tts": "z"},
        ),
        tuning={},
        fixtures={},
        stages={},
        samples_path="",
    )


def test_write_and_load_run(tmp_path: Path) -> None:
    samples = [
        SampleRecord("asr", "zh.wav", 0, first_response_ms=120.0, duration_ms=900.0),
        SampleRecord("asr", "zh.wav", 1, first_response_ms=180.0, duration_ms=950.0),
        SampleRecord("asr", "zh.wav", 2, first_response_ms=150.0, duration_ms=920.0, ok=False, error="bad"),
    ]
    write_run(tmp_path, _document(tmp_path), samples)
    loaded = load_run_document(tmp_path, "abc-123")
    assert loaded is not None
    assert loaded.run_id == "abc-123"
    assert loaded.samples_path == "abc-123/samples.jsonl"
    assert list_runs(tmp_path)[0].run_id == "abc-123"
    assert load_run_document(tmp_path, "missing") is None


def test_summarize_samples_per_stage() -> None:
    samples = [
        SampleRecord("asr", "a", 0, first_response_ms=100.0, ok=True),
        SampleRecord("asr", "a", 1, first_response_ms=150.0, ok=True),
        SampleRecord("asr", "a", 2, first_response_ms=200.0, ok=True),
        SampleRecord("llm", "p", 0, first_response_ms=300.0, ok=True),
    ]
    asr = summarize_samples(samples, "asr")
    assert asr.count == 3
    assert asr.ok == 3
    assert asr.first_response_ms is not None
    assert asr.first_response_ms.p50 == 150.0
    assert summarize_samples(samples, "llm").count == 1
