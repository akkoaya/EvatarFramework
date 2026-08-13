"""Latency budget files and pass/fail comparison against measured runs."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .report import RunDocument
from .stats import MetricSummary

SCHEMA_VERSION = 1
STAGE_METRICS = ("first_response_ms", "duration_ms")


@dataclass(frozen=True, slots=True)
class BudgetStage:
    metric: str
    target_p50: float | None = None
    target_p95: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "target_p50": self.target_p50,
            "target_p95": self.target_p95,
        }


@dataclass(frozen=True, slots=True)
class BudgetFile:
    schema_version: int
    hardware: str
    margin: float
    stages: Mapping[str, BudgetStage]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "hardware": self.hardware,
            "margin": self.margin,
            "stages": {key: value.to_dict() for key, value in self.stages.items()},
        }


@dataclass(frozen=True, slots=True)
class BudgetVerdict:
    stage: str
    passed: bool
    metric: str
    observed_p50: float | None = None
    observed_p95: float | None = None
    target_p50: float | None = None
    target_p95: float | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "passed": self.passed,
            "metric": self.metric,
            "observed_p50": self.observed_p50,
            "observed_p95": self.observed_p95,
            "target_p50": self.target_p50,
            "target_p95": self.target_p95,
            "reason": self.reason,
        }


def default_budget(hardware: str = "dev-machine", margin: float = 0.15) -> BudgetFile:
    return BudgetFile(
        schema_version=SCHEMA_VERSION,
        hardware=hardware,
        margin=margin,
        stages={
            "asr": BudgetStage("first_response_ms"),
            "llm": BudgetStage("first_response_ms"),
            "tts": BudgetStage("first_response_ms"),
            "end_to_end": BudgetStage("duration_ms"),
        },
    )


def budget_from_run(run: RunDocument, margin: float = 0.15) -> BudgetFile:
    stages: dict[str, BudgetStage] = {}
    for stage, summary in run.stages.items():
        metric = "first_response_ms" if summary.first_response_ms else "duration_ms"
        observed = summary.first_response_ms or summary.duration_ms
        if observed is None:
            stages[stage] = BudgetStage(metric)
            continue
        stages[stage] = BudgetStage(metric, observed.p50, observed.p95)
    return BudgetFile(SCHEMA_VERSION, run.hardware.platform, margin, stages)


def load_budget(path: Path) -> BudgetFile:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid budget file {path}") from exc
    if not isinstance(payload, dict):
        raise TypeError(f"invalid budget file {path}")
    margin = payload.get("margin", 0.15)
    stages = payload.get("stages", {})
    if not isinstance(stages, dict):
        raise TypeError(f"invalid budget file {path}")
    return BudgetFile(
        schema_version=int(payload.get("schema_version", SCHEMA_VERSION)),
        hardware=str(payload.get("hardware", "")),
        margin=float(margin),
        stages={
            str(key): BudgetStage(
                metric=str(value.get("metric", "first_response_ms")),
                target_p50=(
                    float(value["target_p50"]) if value.get("target_p50") is not None else None
                ),
                target_p95=(
                    float(value["target_p95"]) if value.get("target_p95") is not None else None
                ),
            )
            for key, value in stages.items()
            if isinstance(key, str) and isinstance(value, dict)
        },
    )


def write_budget(path: Path, budget: BudgetFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(budget.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _summary_for(stage: str, run: RunDocument) -> MetricSummary | None:
    summary = run.stages.get(stage)
    if summary is None:
        return None
    return summary.first_response_ms or summary.duration_ms


def _limit(value: float, margin: float) -> float:
    return value * (1.0 + margin)


def compare_budget(
    run: RunDocument,
    budget: BudgetFile,
    base: RunDocument | None = None,
) -> list[BudgetVerdict]:
    verdicts: list[BudgetVerdict] = []
    for stage, target in budget.stages.items():
        observed = _summary_for(stage, run)
        base_summary = _summary_for(stage, base) if base is not None else None
        if observed is None:
            configured = target.target_p50 is not None or target.target_p95 is not None
            verdicts.append(
                BudgetVerdict(
                    stage=stage,
                    passed=not configured,
                    metric=target.metric,
                    reason="missing_measurement" if configured else "no_measurement",
                )
            )
            continue
        effective_p50 = target.target_p50
        effective_p95 = target.target_p95
        if effective_p50 is None and base_summary is not None:
            effective_p50 = base_summary.p50
        if effective_p95 is None and base_summary is not None:
            effective_p95 = base_summary.p95
        if effective_p50 is None and effective_p95 is None:
            verdicts.append(
                BudgetVerdict(
                    stage=stage,
                    passed=True,
                    metric=target.metric,
                    observed_p50=observed.p50,
                    observed_p95=observed.p95,
                    reason="no_target",
                )
            )
            continue
        p50_limit = _limit(effective_p50, budget.margin) if effective_p50 is not None else None
        p95_limit = _limit(effective_p95, budget.margin) if effective_p95 is not None else None
        passed = True
        reasons: list[str] = []
        if p50_limit is not None and observed.p50 > p50_limit:
            passed = False
            reasons.append("p50_over_budget")
        if p95_limit is not None and observed.p95 > p95_limit:
            passed = False
            reasons.append("p95_over_budget")
        if base_summary is not None and observed.p95 > _limit(base_summary.p95, budget.margin):
            passed = False
            reasons.append("p95_regression_vs_base")
        verdicts.append(
            BudgetVerdict(
                stage=stage,
                passed=passed,
                metric=target.metric,
                observed_p50=observed.p50,
                observed_p95=observed.p95,
                target_p50=effective_p50,
                target_p95=effective_p95,
                reason=";".join(reasons) if reasons else "ok",
            )
        )
    return verdicts


def budget_passed(verdicts: Sequence[BudgetVerdict]) -> bool:
    return all(verdict.passed for verdict in verdicts)
