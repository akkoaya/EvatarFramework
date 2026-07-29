import math

from evatar_framework.tooling.acoustic import analyze, build_echo_fixture


def test_acoustic_report_measures_known_gain() -> None:
    capture = [1000] * 4800
    output = [100] * 4800
    report = analyze(capture, output)
    assert report.erle_db == 20.0
    assert math.isclose(report.output_rms_dbfs, -50.30899869919436)


def test_echo_fixture_is_deterministic_and_delayed() -> None:
    far = [1000] * 960
    near = [0] * 960
    first = build_echo_fixture(far, near, delay_ms=10, noise_dbfs=-120, seed=7)
    second = build_echo_fixture(far, near, delay_ms=10, noise_dbfs=-120, seed=7)
    assert first == second
    assert max(abs(value) for value in first[:480]) <= 1
    assert first[480] == 400
