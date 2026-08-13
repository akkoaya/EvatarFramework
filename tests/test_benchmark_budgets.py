from pathlib import Path

from evatar_framework.benchmark.budgets import (
    BudgetFile,
    BudgetStage,
    budget_from_run,
    budget_passed,
    compare_budget,
    load_budget,
    write_budget,
)
from evatar_framework.benchmark.hardware import HardwareProfile
from evatar_framework.benchmark.report import RunDocument, StageSummary
from evatar_framework.benchmark.stats import MetricSummary


def _run(stages: dict[str, StageSummary]) -> RunDocument:
    return RunDocument(
        schema_version=1,
        run_id="run-1",
        created_at="2026-08-13T00:00:00+00:00",
        track="stage",
        repeat=3,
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
        stages=stages,
        samples_path="",
    )


def _stage(p50: float, p95: float) -> StageSummary:
    return StageSummary(
        count=3,
        ok=3,
        failed=0,
        first_response_ms=MetricSummary(3, p50, p95, p50, p50 - 1, p95),
    )


def test_budget_round_trip(tmp_path: Path) -> None:
    budget = BudgetFile(
        schema_version=1,
        hardware="dev",
        margin=0.15,
        stages={"asr": BudgetStage("first_response_ms", 500.0, 800.0)},
    )
    path = tmp_path / "budgets.json"
    write_budget(path, budget)
    assert load_budget(path).stages["asr"].target_p95 == 800.0


def test_compare_fails_over_budget_and_passes_within_margin() -> None:
    budget = BudgetFile(
        schema_version=1,
        hardware="dev",
        margin=0.15,
        stages={"asr": BudgetStage("first_response_ms", 500.0, 800.0)},
    )
    base = _run({"asr": _stage(450.0, 700.0)})
    fast = _run({"asr": _stage(480.0, 760.0)})
    slow = _run({"asr": _stage(600.0, 950.0)})

    assert budget_passed(compare_budget(fast, budget, base=base))
    assert not budget_passed(compare_budget(slow, budget, base=base))


def test_compare_detects_regression_vs_base_even_under_loose_budget() -> None:
    budget = BudgetFile(
        schema_version=1,
        hardware="dev",
        margin=0.2,
        stages={"asr": BudgetStage("first_response_ms", None, 5000.0)},
    )
    base = _run({"asr": _stage(400.0, 600.0)})
    current = _run({"asr": _stage(450.0, 750.0)})
    verdicts = compare_budget(current, budget, base=base)
    assert not budget_passed(verdicts)
    assert any("regression" in verdict.reason for verdict in verdicts)


def test_budget_from_run_fills_observed_targets() -> None:
    base = _run({"asr": _stage(400.0, 600.0), "end_to_end": StageSummary(3, 3, 0, duration_ms=MetricSummary(3, 2000.0, 2500.0, 2100.0, 1900.0, 2600.0))})
    budget = budget_from_run(base, margin=0.1)
    assert budget.stages["asr"].target_p95 == 600.0
    assert budget.stages["end_to_end"].metric == "duration_ms"
    assert budget.margin == 0.1
