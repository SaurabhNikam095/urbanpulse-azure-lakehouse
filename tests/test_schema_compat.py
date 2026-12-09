"""Tests for the schema compatibility check, including cases that must fail."""

import fastavro

from scripts.validate_schemas import backward_compatibility_errors, check_v1_to_v2, roundtrip

TRIP_ID = {"name": "trip_id", "type": "string"}
FARE = {"name": "fare", "type": "double"}
RECORD = {"trip_id": "TRP-1", "fare": 120.5}


def make_schema(*fields: dict) -> dict:
    return fastavro.parse_schema({"type": "record", "name": "Trip", "fields": list(fields)})


OLD = make_schema(TRIP_ID, FARE)


def test_adding_an_optional_field_with_a_default_is_compatible():
    surge = {"name": "surge", "type": "double", "default": 1.0}
    new = make_schema(TRIP_ID, FARE, surge)
    assert backward_compatibility_errors(OLD, new, RECORD) == []
    assert roundtrip(OLD, new, RECORD)["surge"] == 1.0


def test_adding_a_required_field_without_a_default_is_breaking():
    new = make_schema(TRIP_ID, FARE, {"name": "rating", "type": "double"})
    errors = backward_compatibility_errors(OLD, new, RECORD)
    assert errors
    assert "cannot read" in errors[0]


def test_changing_a_field_type_is_breaking():
    new = make_schema(TRIP_ID, {"name": "fare", "type": "string"})
    assert backward_compatibility_errors(OLD, new, RECORD)


def test_removing_a_field_is_compatible_for_backward_readers():
    new = make_schema(TRIP_ID)
    assert backward_compatibility_errors(OLD, new, RECORD) == []


def test_real_v2_schema_reads_v1_data():
    assert check_v1_to_v2() == []
