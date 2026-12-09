"""Tests for the local fault demo (chaos in, reconciliation out, bug, replay)."""

import pytest

from ingestion import silver
from scripts.local_fault_demo import (
    STREAMS,
    DemoSettings,
    classify_bad,
    render_report,
    run_demo,
)

SMALL = {"trips": 300, "drivers": 20, "ticks": 20}


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_baseline_reconciles_for_several_seeds(seed, tmp_path):
    result = run_demo(DemoSettings(seed=seed, **SMALL), tmp_path)
    for stream in STREAMS:
        outcome = result.baseline[stream]
        assert outcome.conserved
        assert outcome.duplicates_match
        assert outcome.late_within_injected


def test_a_deliberate_bug_is_detected_and_replay_matches_the_baseline(tmp_path):
    result = run_demo(DemoSettings(seed=5, **SMALL), tmp_path)
    assert result.bug_detected
    assert not result.buggy["trips"].duplicates_match
    assert result.buggy["gps"].core_checks_pass
    assert result.replay_matches
    assert result.ok


def test_raw_files_are_never_changed(tmp_path):
    result = run_demo(DemoSettings(seed=5, **SMALL), tmp_path)
    assert result.hashes_before == result.hashes_after


def test_the_bug_is_removed_after_the_demo(tmp_path):
    original = silver._dedupe_key
    run_demo(DemoSettings(seed=5, **SMALL), tmp_path)
    assert silver._dedupe_key is original


def test_same_settings_give_the_same_counts(tmp_path):
    first = run_demo(DemoSettings(seed=9, **SMALL), tmp_path / "a")
    second = run_demo(DemoSettings(seed=9, **SMALL), tmp_path / "b")
    for stream in STREAMS:
        assert first.baseline[stream].signature() == second.baseline[stream].signature()


def test_classify_bad_recognises_each_kind():
    assert classify_bad({"pickup_lat": None, "pickup_lng": 1.0}, "trips") == "null_coordinates"
    assert classify_bad({"pickup_lat": 120.0, "pickup_lng": 1.0}, "trips") == "invalid_latitude"
    good_trip = {"pickup_lat": 18.5, "pickup_lng": 73.8, "fare": None, "event_type": "requested"}
    assert classify_bad(good_trip, "trips") is None
    assert classify_bad({**good_trip, "fare": -5.0}, "trips") == "negative_fare"
    assert classify_bad({**good_trip, "event_type": "teleported"}, "trips") == "unknown_event_type"
    good_payment = {"amount": 50.0, "method": "UPI", "trip_id": "TRP-1"}
    assert classify_bad(good_payment, "payments") is None
    assert classify_bad({**good_payment, "method": "BITCOIN"}, "payments") == "unknown_method"


def test_report_says_it_is_a_local_run(tmp_path):
    report = render_report(run_demo(DemoSettings(seed=5, **SMALL), tmp_path))
    assert "Local run, not a cloud run" in report
    assert "Overall: PASS" in report
