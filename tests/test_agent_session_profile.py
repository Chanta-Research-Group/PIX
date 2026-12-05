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
BOOT_SCOPE_PATH = FIXTURE_DIR / "two_boots_terminal_scope.ocel.json"
EXPECTED_PATH = FIXTURE_DIR / "expected_analysis.json"

S05 = "sess_00000000000000000000000000000005"
S03 = "sess_00000000000000000000000000000003"
S02 = "sess_00000000000000000000000000000002"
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


def test_terminal_objects_scoped_by_boot() -> None:
    log = read_ocel(BOOT_SCOPE_PATH)
    terminals = tuple(obj for obj in log.objects if obj.type == "terminal")
    assert len(terminals) == 2
    assert {obj.id for obj in terminals} == {
        "boot-1::term-shared",
        "boot-2::term-shared",
    }
    result = discover_ocdfg(
        log, OCDFGSpec(("terminal",), qualifiers=("source",), tie_policy="event_id")
    )
    assert result.status is ComputeStatus.COMPUTED
    edge = next(
        e
        for e in result.value.graphs[0].edges
        if e.source_activity == "session_started"
        and e.target_activity == "status_working"
    )
    assert edge.unique_object_count == 2
    assert edge.occurrence_count == 2


def test_status_unknown_not_synthesized_for_s05(log) -> None:
    events = {event.type for event in log.events_for_object(S05)}
    assert "status_unknown" not in events
    ordered = tuple(
        event.type
        for event in sorted(
            log.events_for_object(S05),
            key=lambda item: (item.time, item.id),
        )
    )
    assert ordered[:2] == ("session_started", "status_working")


def test_status_unknown_only_when_present_in_log(log) -> None:
    unknown = log.events_by_type("status_unknown")
    for event in unknown:
        assert event.type == "status_unknown"
    # Silence between observations is not an event (e.g. s05 has no unknown row).
    assert not any(
        event.type == "status_unknown" for event in log.events_for_object(S05)
    )


def test_resumed_from_is_directed_session_relation(log) -> None:
    outgoing = log.outgoing_o2o(S03)
    assert any(
        rel.target == S02 and rel.qualifier == "resumed_from" for rel in outgoing
    )
    assert not any(rel.qualifier == "resumed_from" for rel in log.outgoing_o2o(S02))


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
