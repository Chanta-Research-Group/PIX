"""Agent-session OCEL profile fixture, expected analyses, and example script."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from pix.api import (
    ExecutionSpec,
    OCDFGSpec,
    TemporalSpec,
    VariantSpec,
    discover_executions,
    discover_ocdfg,
    discover_variants,
    measure_temporal,
    read_ocel,
)
from pix.contracts.result import ComputeStatus
from pix.ocel import validate
from pix.ocel.ingest import import_ocel

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "agent_session"
FIXTURE_PATH = FIXTURE_DIR / "two_agents.ocel.json"
EXPECTED_PATH = FIXTURE_DIR / "expected_analysis.json"
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "agent_session_states.py"


def _load_expected() -> dict:
    return json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def log():
    return read_ocel(FIXTURE_PATH)


@pytest.fixture(scope="module")
def expected() -> dict:
    return _load_expected()


def test_fixture_validates() -> None:
    imported = import_ocel(FIXTURE_PATH)
    assert imported.valid, imported.import_issues
    report = validate(imported.candidate)
    assert report.valid, report.issues


def test_reader_loads_fixture(log) -> None:
    assert len(log.events) == _load_expected()["plain_arithmetic"]["event_count_total"]


def test_event_counts_match_expected(log, expected) -> None:
    by_type = dict(Counter(event.type for event in log.events))
    assert by_type == expected["plain_arithmetic"]["event_count_by_activity"]


def test_ocdfg_session_subject_edges(log, expected) -> None:
    spec = expected["pix"]["ocdfg"]["spec"]
    result = discover_ocdfg(
        log,
        OCDFGSpec(
            tuple(spec["object_types"]),
            qualifiers=tuple(spec["qualifiers"]),
            tie_policy=spec["tie_policy"],
        ),
    )
    assert result.status is ComputeStatus.COMPUTED
    edges = {
        (edge.source_activity, edge.target_activity): edge
        for edge in result.value.graphs[0].edges
    }
    for row in expected["pix"]["ocdfg"]["edges"]:
        key = (row["source_activity"], row["target_activity"])
        edge = edges[key]
        assert edge.occurrence_count == row["occurrence_count"]
        assert edge.unique_object_count == row["unique_object_count"]
        assert edge.event_pair_count == row["event_pair_count"]


def test_temporal_working_to_blocked(log, expected) -> None:
    spec = expected["pix"]["temporal"]["spec"]
    gap_spec = expected["pix"]["temporal"]["gap"]
    result = measure_temporal(
        log,
        TemporalSpec(
            spec["object_type"],
            qualifiers=tuple(spec["qualifiers"]),
            tie_policy=spec["tie_policy"],
        ),
    )
    assert result.status is ComputeStatus.COMPUTED
    gap = next(
        item
        for item in result.value.gaps
        if item.source_activity == gap_spec["source_activity"]
        and item.target_activity == gap_spec["target_activity"]
    )
    duration = gap.duration
    assert duration.population_count == gap_spec["population_count"]
    assert duration.sample_count == gap_spec["sample_count"]
    assert duration.total_microseconds == gap_spec["total_microseconds"]


def test_session_variants(log, expected) -> None:
    spec = expected["pix"]["variants"]["execution_spec"]
    executions = discover_executions(
        log,
        ExecutionSpec(
            spec["method"],
            object_types=tuple(spec["object_types"]),
            qualifiers=tuple(spec["qualifiers"]),
            leading_object_type=spec["leading_object_type"],
            tie_policy=spec["tie_policy"],
        ),
    )
    assert executions.status is ComputeStatus.COMPUTED
    assert (
        len(executions.value.executions)
        == expected["pix"]["variants"]["execution_count"]
    )
    variants = discover_variants(executions, VariantSpec())
    assert variants.status is ComputeStatus.COMPUTED
    assert len(variants.value.variants) == expected["pix"]["variants"]["variant_count"]


def test_example_script_end_to_end(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            str(EXAMPLE),
            "--fixture",
            str(FIXTURE_PATH),
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
