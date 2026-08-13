from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from evatar_framework.benchmark.hardware import HardwareProfile
from evatar_framework.benchmark.report import RunDocument, SampleRecord, write_run
from evatar_framework.core.config import Settings
from evatar_framework.runtime.web import create_app


def _write_run(tmp_path: Path) -> None:
    run = RunDocument(
        schema_version=1,
        run_id="abc-123",
        created_at="2026-08-13T00:00:00+00:00",
        track="stage",
        repeat=1,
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
    write_run(
        tmp_path,
        run,
        [SampleRecord("asr", "zh.wav", 0, first_response_ms=120.0, duration_ms=900.0)],
    )


def test_benchmark_endpoints_are_read_only(tmp_path: Path) -> None:
    _write_run(tmp_path)
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        listing = client.get("/api/benchmarks")
        assert listing.status_code == 200
        assert listing.json()["items"][0]["run_id"] == "abc-123"
        detail = client.get("/api/benchmarks/abc-123")
        assert detail.status_code == 200
        assert detail.json()["samples_path"] == "abc-123/samples.jsonl"
        assert client.get("/api/benchmarks/not-found").status_code == 404
