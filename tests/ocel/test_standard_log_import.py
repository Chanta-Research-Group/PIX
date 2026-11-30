"""Synthetic regressions for OCEL 2.0 standard-log compatibility import rules."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pix.ocel import ImportFormat, ImportStatus, OCELImportError, import_ocel, read_ocel

STAMP = "2026-08-22T10:00:00Z"
EPOCH_Z = "1970-01-01T00:00:00Z"
EPOCH_NAIVE = "1970-01-01T00:00:00"


def _base_document() -> dict[str, object]:
    return {
        "eventTypes": [{"name": "A", "attributes": []}],
        "objectTypes": [
            {
                "name": "Item",
                "attributes": [{"name": "code", "type": "string"}],
            }
        ],
        "events": [
            {
                "id": "e1",
                "type": "A",
                "time": STAMP,
                "attributes": [],
                "relationships": [],
            }
        ],
        "objects": [
            {
                "id": "o1",
                "type": "Item",
                "attributes": [
                    {"name": "code", "time": EPOCH_Z, "value": "A"},
                ],
                "relationships": [],
            }
        ],
    }


def test_json_numeric_string_attribute_is_coerced(tmp_path: Path) -> None:
    document = _base_document()
    document["objects"][0]["attributes"][0]["value"] = 42
    path = tmp_path / "numeric.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path)

    assert result.valid
    assert result.candidate.objects[0].attributes[0].value == "42"
    assert any(
        item.code == "string_value_from_nonstring" for item in result.transformations
    )
    assert any(
        issue.code == "string_value_from_nonstring"
        for issue in result.import_issues
        if issue.level.value == "warning"
    )


def test_json_numeric_string_attribute_rejected_in_strict(tmp_path: Path) -> None:
    document = _base_document()
    document["objects"][0]["attributes"][0]["value"] = 42
    path = tmp_path / "strict.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path, strict=True)

    assert result.status is ImportStatus.MAPPING_INVALID
    assert result.import_issues[0].code == "string_required"


def test_duplicate_object_attribute_time_notations_merge(tmp_path: Path) -> None:
    document = _base_document()
    document["objects"][0]["attributes"] = [
        {"name": "code", "time": EPOCH_Z, "value": "X"},
        {"name": "code", "time": EPOCH_NAIVE, "value": "X"},
    ]
    path = tmp_path / "duplicates.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path)

    assert result.valid
    assert len(result.candidate.objects[0].attributes) == 1
    assert result.candidate.objects[0].attributes[0].time == datetime(
        1970, 1, 1, tzinfo=timezone.utc
    )
    assert any(
        item.code == "merged_duplicate_object_attribute"
        for item in result.transformations
    )


def test_duplicate_object_attribute_with_different_value_still_rejects(
    tmp_path: Path,
) -> None:
    document = _base_document()
    document["objects"][0]["attributes"] = [
        {"name": "code", "time": EPOCH_Z, "value": "A"},
        {"name": "code", "time": EPOCH_NAIVE, "value": "B"},
    ]
    path = tmp_path / "conflict.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path)

    assert result.status is ImportStatus.MAPPING_INVALID


def test_duplicate_object_assignment_merge_rejected_in_strict(tmp_path: Path) -> None:
    document = _base_document()
    document["objects"][0]["attributes"] = [
        {"name": "code", "time": EPOCH_Z, "value": "X"},
        {"name": "code", "time": EPOCH_NAIVE, "value": "X"},
    ]
    path = tmp_path / "strict-dup.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path, strict=True)

    assert result.status is ImportStatus.MAPPING_INVALID
    assert result.import_issues[0].code == "duplicate_object_attribute_assignment"


def _write_attributeless_sqlite(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
CREATE TABLE event_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE object_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE event (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE object (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE event_object (ocel_event_id TEXT, ocel_object_id TEXT, ocel_qualifier TEXT);
CREATE TABLE object_object (ocel_source_id TEXT, ocel_target_id TEXT, ocel_qualifier TEXT);
CREATE TABLE event_a (ocel_id TEXT, ocel_time TIMESTAMP);
CREATE TABLE object_forklift (ocel_id TEXT);
INSERT INTO event_map_type VALUES ('A', 'a');
INSERT INTO object_map_type VALUES ('Forklift', 'forklift'), ('Item', 'item');
INSERT INTO event VALUES ('e1', 'A');
INSERT INTO object VALUES ('o1', 'Item'), ('f1', 'Forklift');
INSERT INTO event_a VALUES ('e1', '2026-08-22T10:00:00Z');
INSERT INTO object_forklift VALUES ('f1');
CREATE TABLE object_item (
    ocel_id TEXT, ocel_time TIMESTAMP, ocel_changed_field TEXT, code TEXT
);
INSERT INTO object_item VALUES ('o1', '1970-01-01T00:00:00Z', NULL, 'A');
"""
        )
        connection.commit()
    finally:
        connection.close()


def test_attributeless_object_table_accepted_with_warning(tmp_path: Path) -> None:
    path = tmp_path / "attributeless.sqlite"
    _write_attributeless_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE)

    assert result.valid
    fork = next(item for item in result.candidate.objects if item.id == "f1")
    assert fork.attributes == ()
    assert any(
        item.code == "sqlite_attributeless_object_table"
        for item in result.transformations
    )


def test_attributeless_object_table_rejected_in_strict(tmp_path: Path) -> None:
    path = tmp_path / "strict-attributeless.sqlite"
    _write_attributeless_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE, strict=True)

    assert result.status is ImportStatus.SCHEMA_INVALID
    assert result.import_issues[0].code == "missing_sqlite_column"


def _write_null_time_sqlite(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
CREATE TABLE event_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE object_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE event (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE object (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE event_object (ocel_event_id TEXT, ocel_object_id TEXT, ocel_qualifier TEXT);
CREATE TABLE object_object (ocel_source_id TEXT, ocel_target_id TEXT, ocel_qualifier TEXT);
CREATE TABLE event_a (ocel_id TEXT, ocel_time TIMESTAMP);
CREATE TABLE object_item (
    ocel_id TEXT, ocel_time TIMESTAMP, ocel_changed_field TEXT, code TEXT
);
INSERT INTO event_map_type VALUES ('A', 'a');
INSERT INTO object_map_type VALUES ('Item', 'item');
INSERT INTO event VALUES ('e1', 'A');
INSERT INTO object VALUES ('o1', 'Item');
INSERT INTO event_a VALUES ('e1', '2026-08-22T10:00:00Z');
INSERT INTO object_item VALUES ('o1', NULL, 'code', 'X');
"""
        )
        connection.commit()
    finally:
        connection.close()


def test_null_object_attribute_time_uses_epoch_with_warning(tmp_path: Path) -> None:
    path = tmp_path / "null-time.sqlite"
    _write_null_time_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE)

    assert result.valid
    attr = result.candidate.objects[0].attributes[0]
    assert attr.time == datetime(1970, 1, 1, tzinfo=timezone.utc)
    assert any(
        item.code == "sqlite_null_object_attribute_time"
        for item in result.transformations
    )


def test_read_ocel_strict_rejects_duplicate_merge(tmp_path: Path) -> None:
    document = _base_document()
    document["objects"][0]["attributes"] = [
        {"name": "code", "time": EPOCH_Z, "value": "X"},
        {"name": "code", "time": EPOCH_NAIVE, "value": "X"},
    ]
    path = tmp_path / "read-strict-dup.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(OCELImportError):
        read_ocel(path, strict=True)


def _write_conflicting_epoch_sqlite(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
CREATE TABLE event_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE object_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE event (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE object (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE event_object (ocel_event_id TEXT, ocel_object_id TEXT, ocel_qualifier TEXT);
CREATE TABLE object_object (ocel_source_id TEXT, ocel_target_id TEXT, ocel_qualifier TEXT);
CREATE TABLE event_a (ocel_id TEXT, ocel_time TIMESTAMP);
CREATE TABLE object_item (
    ocel_id TEXT, ocel_time TIMESTAMP, ocel_changed_field TEXT, code TEXT
);
INSERT INTO event_map_type VALUES ('A', 'a');
INSERT INTO object_map_type VALUES ('Item', 'item');
INSERT INTO event VALUES ('e1', 'A');
INSERT INTO object VALUES ('o1', 'Item');
INSERT INTO event_a VALUES ('e1', '2026-08-22T10:00:00Z');
INSERT INTO object_item VALUES ('o1', '1970-01-01T00:00:00Z', 'code', 'A');
INSERT INTO object_item VALUES ('o1', NULL, 'code', 'B');
"""
        )
        connection.commit()
    finally:
        connection.close()


def test_two_epoch_assignments_with_different_values_rejected(tmp_path: Path) -> None:
    path = tmp_path / "epoch-conflict.sqlite"
    _write_conflicting_epoch_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE)

    assert result.status is ImportStatus.MAPPING_INVALID


def _write_null_time_between_changes_sqlite(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
CREATE TABLE event_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE object_map_type (ocel_type TEXT, ocel_type_map TEXT);
CREATE TABLE event (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE object (ocel_id TEXT, ocel_type TEXT);
CREATE TABLE event_object (ocel_event_id TEXT, ocel_object_id TEXT, ocel_qualifier TEXT);
CREATE TABLE object_object (ocel_source_id TEXT, ocel_target_id TEXT, ocel_qualifier TEXT);
CREATE TABLE event_a (ocel_id TEXT, ocel_time TIMESTAMP);
CREATE TABLE object_item (
    ocel_id TEXT, ocel_time TIMESTAMP, ocel_changed_field TEXT, code TEXT
);
INSERT INTO event_map_type VALUES ('A', 'a');
INSERT INTO object_map_type VALUES ('Item', 'item');
INSERT INTO event VALUES ('e1', 'A');
INSERT INTO object VALUES ('o1', 'Item');
INSERT INTO event_a VALUES ('e1', '2026-08-22T10:00:00Z');
INSERT INTO object_item VALUES ('o1', '2020-01-01T00:00:00Z', NULL, 'early');
INSERT INTO object_item VALUES ('o1', NULL, 'code', 'between');
INSERT INTO object_item VALUES ('o1', '2021-01-01T00:00:00Z', 'code', 'late');
"""
        )
        connection.commit()
    finally:
        connection.close()


def test_null_ocel_time_between_change_rows_accepted_with_warning(
    tmp_path: Path,
) -> None:
    path = tmp_path / "null-between.sqlite"
    _write_null_time_between_changes_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE)

    assert result.valid
    attrs = result.candidate.objects[0].attributes
    assert any(
        attribute.time == datetime(1970, 1, 1, tzinfo=timezone.utc) and attribute.value == "between"
        for attribute in attrs
    )
    assert any(
        item.code == "sqlite_null_object_attribute_time"
        for item in result.transformations
    )


def test_null_ocel_time_between_change_rows_rejected_in_strict(
    tmp_path: Path,
) -> None:
    path = tmp_path / "strict-null-between.sqlite"
    _write_null_time_between_changes_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE, strict=True)

    assert result.status is ImportStatus.MAPPING_INVALID
    assert result.import_issues[0].code == "null_object_attribute_time"


def test_strict_import_still_accepts_timezone_assumption(tmp_path: Path) -> None:
    document = _base_document()
    document["events"][0]["time"] = "2026-08-22T10:00:00"
    path = tmp_path / "naive-strict.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    result = import_ocel(path, strict=True)

    assert result.valid
    assert any(
        item.code == "timezone_assumed_utc" for item in result.transformations
    )
    read_ocel(path, strict=True)


def test_read_ocel_strict_rejects_null_sqlite_time(tmp_path: Path) -> None:
    path = tmp_path / "read-strict-null.sqlite"
    _write_null_time_sqlite(path)

    with pytest.raises(OCELImportError):
        read_ocel(path, format=ImportFormat.OCEL20_SQLITE, strict=True)


def test_null_object_attribute_time_rejected_in_strict(tmp_path: Path) -> None:
    path = tmp_path / "strict-null.sqlite"
    _write_null_time_sqlite(path)

    result = import_ocel(path, format=ImportFormat.OCEL20_SQLITE, strict=True)

    assert result.status is ImportStatus.MAPPING_INVALID
    assert result.import_issues[0].code == "null_object_attribute_time"