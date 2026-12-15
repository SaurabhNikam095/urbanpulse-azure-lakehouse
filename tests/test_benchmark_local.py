"""Tests for the local benchmark script."""

from scripts.benchmark_local import STAGES, main, measure, render_report
from scripts.local_fault_demo import DemoSettings

TINY = DemoSettings(seed=1, trips=80, drivers=10, ticks=10)


def test_every_stage_is_timed_with_a_positive_time():
    timings = measure(TINY, repeats=2)
    assert [t.stage for t in timings] == list(STAGES)
    assert all(t.median_seconds > 0 and t.records > 0 for t in timings)


def test_bronze_handles_at_least_as_many_records_as_silver_receives():
    timings = {t.stage: t for t in measure(TINY, repeats=1)}
    assert timings["bronze"].records >= timings["silver"].records


def test_report_is_labelled_as_a_local_benchmark():
    report = render_report(TINY, 1, measure(TINY, repeats=1))
    assert "not an Azure benchmark" in report
    assert "Records per second" in report


def test_command_line_entry_writes_the_report(tmp_path, capsys):
    target = tmp_path / "bench.md"
    args = ["--trips", "60", "--drivers", "8", "--ticks", "8", "--repeats", "1"]
    code = main([*args, "--report", str(target)])
    assert code == 0
    assert target.exists()
    assert "Local benchmark" in capsys.readouterr().out
