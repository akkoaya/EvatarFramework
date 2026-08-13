"""Run metadata, JSONL samples, and summarized reports."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .hardware import HardwareProfile
from .stats import MetricSummary, summarize

SCHEMA_VERSION = 1


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8]


@dataclass(frozen=True, slots=True)
class StageSummary:
    count: int
    ok: int
    failed: int
    first_response_ms: MetricSummary | None = None
    duration_ms: MetricSummary | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "ok": self.ok,
            "failed": self.failed,
            "first_response_ms": (
                self.first_response_ms.to_dict() if self.first_response_ms else None
            ),
            "duration_ms": self.duration_ms.to_dict() if self.duration_ms else None,
        }


@dataclass(frozen=True, slots=True)
class RunDocument:
    schema_version: int
    run_id: str
    created_at: str
    track: str
    repeat: int
    status: str
    hardware: HardwareProfile
    tuning: Mapping[str, Any]
    fixtures: Mapping[str, Any]
    stages: Mapping[str, StageSummary]
    samples_path: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "track": self.track,
            "repeat": self.repeat,
            "status": self.status,
            "hardware": self.hardware.to_dict(),
            "tuning": dict(self.tuning),
            "fixtures": dict(self.fixtures),
            "stages": {key: value.to_dict() for key, value in self.stages.items()},
            "samples_path": self.samples_path,
        }

    def list_summary(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "created_at": self.created_at,
            "track": self.track,
            "repeat": self.repeat,
            "status": self.status,
            "hardware": self.hardware.to_dict(),
            "stages": {key: value.to_dict() for key, value in self.stages.items()},
        }


@dataclass(frozen=True, slots=True)
class SampleRecord:
    stage: str
    fixture: str
    repeat: int
    first_response_ms: float | None = None
    duration_ms: float | None = None
    ok: bool = True
    error: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "fixture": self.fixture,
            "repeat": self.repeat,
            "first_response_ms": self.first_response_ms,
            "duration_ms": self.duration_ms,
            "ok": self.ok,
            "error": self.error,
            "extra": dict(self.extra),
        }


def runs_root(data_dir: Path) -> Path:
    return data_dir / "benchmark" / "runs"


def run_path(data_dir: Path, run_id: str) -> Path:
    return runs_root(data_dir) / run_id


def run_document_path(data_dir: Path, run_id: str) -> Path:
    return run_path(data_dir, run_id) / "run.json"


def samples_path(data_dir: Path, run_id: str) -> Path:
    return run_path(data_dir, run_id) / "samples.jsonl"


def write_run(
    data_dir: Path,
    run: RunDocument,
    samples: Sequence[SampleRecord],
) -> Path:
    directory = run_path(data_dir, run.run_id)
    directory.mkdir(parents=True, exist_ok=True)
    samples_file = samples_path(data_dir, run.run_id)
    with samples_file.open("w", encoding="utf-8") as stream:
        for sample in samples:
            stream.write(json.dumps(sample.to_dict(), ensure_ascii=False) + "\n")
    document = run_document_path(data_dir, run.run_id)
    payload = run.to_dict()
    payload["samples_path"] = str(samples_file.relative_to(runs_root(data_dir))).replace("\\", "/")
    document.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return document


def _parse_stage_summary(payload: Mapping[str, Any]) -> StageSummary:
    def parse_metric(name: str) -> MetricSummary | None:
        value = payload.get(name)
        if not isinstance(value, dict):
            return None
        return MetricSummary(
            count=int(value.get("count", 0)),
            p50=float(value.get("p50", 0.0)),
            p95=float(value.get("p95", 0.0)),
            mean=float(value.get("mean", 0.0)),
            min=float(value.get("min", 0.0)),
            max=float(value.get("max", 0.0)),
        )

    return StageSummary(
        count=int(payload.get("count", 0)),
        ok=int(payload.get("ok", 0)),
        failed=int(payload.get("failed", 0)),
        first_response_ms=parse_metric("first_response_ms"),
        duration_ms=parse_metric("duration_ms"),
    )


def load_run_document(data_dir: Path, run_id: str) -> RunDocument | None:
    path = run_document_path(data_dir, run_id)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    hardware = payload.get("hardware")
    stages = payload.get("stages")
    if not isinstance(hardware, dict) or not isinstance(stages, dict):
        return None
    return RunDocument(
        schema_version=int(payload.get("schema_version", SCHEMA_VERSION)),
        run_id=str(payload.get("run_id", run_id)),
        created_at=str(payload.get("created_at", "")),
        track=str(payload.get("track", "stage")),
        repeat=int(payload.get("repeat", 0)),
        status=str(payload.get("status", "unknown")),
        hardware=HardwareProfile(
            platform=str(hardware.get("platform", "")),
            cpu=str(hardware.get("cpu", "")),
            cores=int(hardware.get("cores", 0)),
            memory_gb=(
                float(hardware["memory_gb"]) if hardware.get("memory_gb") is not None else None
            ),
            gpu=str(hardware["gpu"]) if hardware.get("gpu") else None,
            python=str(hardware.get("python", "")),
            framework=str(hardware.get("framework", "")),
            providers={
                str(key): str(value)
                for key, value in hardware.get("providers", {}).items()
                if isinstance(key, str) and isinstance(value, str)
            },
        ),
        tuning=payload.get("tuning", {}) if isinstance(payload.get("tuning"), dict) else {},
        fixtures=payload.get("fixtures", {}) if isinstance(payload.get("fixtures"), dict) else {},
        stages={
            str(key): _parse_stage_summary(value)
            for key, value in stages.items()
            if isinstance(key, str) and isinstance(value, dict)
        },
        samples_path=str(payload.get("samples_path", "")),
    )


def list_runs(data_dir: Path) -> list[RunDocument]:
    root = runs_root(data_dir)
    if not root.is_dir():
        return []
    documents: list[RunDocument] = []
    for directory in root.iterdir():
        if not directory.is_dir():
            continue
        document = load_run_document(data_dir, directory.name)
        if document is not None:
            documents.append(document)
    return sorted(documents, key=lambda item: item.created_at, reverse=True)


def summarize_samples(
    samples: Sequence[SampleRecord], stage: str
) -> StageSummary:
    stage_samples = [sample for sample in samples if sample.stage == stage]
    first = [sample.first_response_ms for sample in stage_samples if sample.first_response_ms is not None]
    duration = [sample.duration_ms for sample in stage_samples if sample.duration_ms is not None]
    return StageSummary(
        count=len(stage_samples),
        ok=sum(1 for sample in stage_samples if sample.ok),
        failed=sum(1 for sample in stage_samples if not sample.ok),
        first_response_ms=summarize(first) if first else None,
        duration_ms=summarize(duration) if duration else None,
    )


def validate_run_id(run_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._-]+", run_id))
