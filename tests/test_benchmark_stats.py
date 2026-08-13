from evatar_framework.benchmark.stats import percentile, summarize


def test_percentile_nearest_rank() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert percentile(values, 50) == 5.0
    assert percentile(values, 95) == 10.0
    assert percentile([], 95) == 0.0


def test_summarize_reports_count_and_bounds() -> None:
    summary = summarize([10.0, 20.0, 30.0])
    assert summary.count == 3
    assert summary.min == 10.0
    assert summary.max == 30.0
    assert summary.p50 == 20.0
    assert summary.mean == 20.0
    assert summarize([]).count == 0
