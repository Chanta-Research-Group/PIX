"""Declared-string coercion from JSON and SQLite primitives."""

from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path

import pytest

from pix.ocel import import_ocel
from pix.ocel.ingest.formats.common import _declared_string_from_primitive


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5, "5"),
        (5.0, "5.0"),
        (0.00001, "0.00001"),
        (1.0, "1.0"),
        (True, "true"),
        (False, "false"),
        (0.30000000000000004, "0.30000000000000004"),
        (1e-20, "0.00000000000000000001"),
    ],
)
def test_declared_string_primitive_rendering(
    value: object,
    expected: str,
) -> None:
    assert _declared_string_from_primitive(value) == expected


def test_declared_string_large_integral_float() -> None:
    assert _declared_string_from_primitive(1e9) == "1000000000.0"


def test_declared_string_2p5e300_lossless_plain_decimal() -> None:
    value = 2.5e300
    text = _declared_string_from_primitive(value)
    assert "e" not in text.lower()
    assert text.endswith(".0")
    assert float(Decimal(text)) == value


def test_distinct_floats_never_collide() -> None:
    left = _declared_string_from_primitive(0.30000000000000004)
    right = _declared_string_from_primitive(0.3)
    assert left != right
    assert left == "0.30000000000000004"


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_nonfinite_float_coercion_rejected(value: float) -> None:
    with pytest.raises(TypeError, match="non-finite"):
        _declared_string_from_primitive(value)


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