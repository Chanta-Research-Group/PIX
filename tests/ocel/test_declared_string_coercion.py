"""Declared-string coercion from JSON and SQLite primitives."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pix.ocel import ImportStatus, import_ocel
from pix.ocel.ingest.formats.common import _declared_string_from_primitive


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5, "5"),
        (5.0, "5.0"),
        (0.00001, "0.00001"),
        (1e9, "1000000000.0"),
        (True, "true"),
        (False, "false"),
    ],
)
def test_declared_string_primitive_rendering(value: object, expected: str) -> None:
    assert _declared_string_from_primitive(value) == expected


def _write_json(path: Path, value: object) -> None:
    document = {
        "eventTypes": [],
        "objectTypes": [
            {"name": "Item", "attributes": [{"name": "code", "type": "string"}]}
        ],
        "events": [],
        "objects": [
            {
                "id": "o1",
                "type": "Item",
                "attributes": [
                    {
                        "name": "code",
                        "time": "1970-01-01T00:00:00Z",
                        "value": value,
                    }
                ],
                "relationships": [],
            }
        ],
    }
    path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize(
    ("value", "expected"),
    [(5, "5"), (5.0, "5.0"), (0.00001, "0.00001"), (True, "true")],
)
def test_json_import_uses_declared_string_rendering(
    tmp_path: Path,
    value: object,
    expected: str,
) -> None:
    path = tmp_path / "sample.json"
    _write_json(path, value)
    result = import_ocel(path)
    assert result.valid
    assert result.candidate.objects[0].attributes[0].value == expected