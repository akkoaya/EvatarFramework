"""Percentile and summary statistics for latency samples."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile; 0.0 for an empty sample set."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = max(0, min(len(ordered) - 1, round((q / 100.0) * (len(ordered) - 1))))
    return float(ordered[rank])


@dataclass(frozen=True, slots=True)
class MetricSummary:
    count: int
    p50: float
    p95: float
    mean: float
    min: float
    max: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "p50": round(self.p50, 2),
            "p95": round(self.p95, 2),
            "mean": round(self.mean, 2),
            "min": round(self.min, 2),
            "max": round(self.max, 2),
        }


def summarize(values: Sequence[float]) -> MetricSummary:
    ordered = [float(value) for value in values]
    if not ordered:
        return MetricSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return MetricSummary(
        count=len(ordered),
        p50=percentile(ordered, 50),
        p95=percentile(ordered, 95),
        mean=sum(ordered) / len(ordered),
        min=min(ordered),
        max=max(ordered),
    )
