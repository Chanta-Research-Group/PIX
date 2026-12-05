"""Synthetic agent-session OCEL: validate, count activities, and run native analyses.

Run: python examples/agent_session_states.py
Optional: python examples/agent_session_states.py --fixture /path/to/two_agents.ocel.json
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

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

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = (
    REPO_ROOT / "tests" / "fixtures" / "agent_session" / "two_agents.ocel.json"
)

SESSION_SUBJECT = ("subject",)
OCDFG_SPEC = OCDFGSpec(("session",), qualifiers=SESSION_SUBJECT, tie_policy="event_id")
TEMPORAL_SPEC = TemporalSpec(
    "session", qualifiers=SESSION_SUBJECT, tie_policy="event_id"
)
EXECUTION_SPEC = ExecutionSpec(
    "leading_object_nearest_type",
    object_types=("session",),
    qualifiers=SESSION_SUBJECT,
    leading_object_type="session",
    tie_policy="event_id",
)


def fixture_path(explicit: Path | None) -> Path:
    return explicit if explicit is not None else DEFAULT_FIXTURE


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=None)
    args = parser.parse_args()
    path = fixture_path(args.fixture)
    imported = import_ocel(path)
    if not imported.valid:
        print("import failed:", imported.import_issues, file=sys.stderr)
        return 1
    report = validate(imported.candidate)
    if not report.valid:
        print("validation failed:", report.issues, file=sys.stderr)
        return 1
    log = read_ocel(path)

    # Plain arithmetic over fixture rows (not a PIX analysis operator).
    by_activity = Counter(event.type for event in log.events)
    print("=== Event counts per activity (plain arithmetic, not PIX) ===")
    for activity in sorted(by_activity):
        print(f"  {activity}: {by_activity[activity]}")
    print(f"  total: {sum(by_activity.values())}")

    ocdfg = discover_ocdfg(log, OCDFG_SPEC)
    print("\n=== discover_ocdfg (session, qualifier subject) ===")
    print(f"  status: {ocdfg.status.value}")
    if ocdfg.status is ComputeStatus.COMPUTED:
        graph = ocdfg.value.graphs[0]
        interesting = (
            ("session_started", "status_unknown"),
            ("status_working", "status_blocked"),
        )
        for source, target in interesting:
            edge = next(
                (
                    item
                    for item in graph.edges
                    if item.source_activity == source and item.target_activity == target
                ),
                None,
            )
            if edge is None:
                print(f"  missing edge {source} -> {target}")
            else:
                print(
                    f"  {source} -> {target}: "
                    f"occurrences={edge.occurrence_count} "
                    f"unique_objects={edge.unique_object_count} "
                    f"event_pairs={edge.event_pair_count}"
                )

    temporal = measure_temporal(log, TEMPORAL_SPEC)
    print("\n=== measure_temporal (session, qualifier subject) ===")
    print(f"  status: {temporal.status.value}")
    if temporal.status is ComputeStatus.COMPUTED:
        gap = next(
            (
                item
                for item in temporal.value.gaps
                if item.source_activity == "status_working"
                and item.target_activity == "status_blocked"
            ),
            None,
        )
        if gap is not None:
            duration = gap.duration
            print(
                f"  status_working -> status_blocked: "
                f"samples={duration.sample_count} "
                f"total_us={duration.total_microseconds}"
            )

    executions = discover_executions(log, EXECUTION_SPEC)
    variants = discover_variants(executions, VariantSpec())
    print("\n=== discover_executions + discover_variants (session leading) ===")
    print(f"  executions: {executions.status.value}")
    if executions.status is ComputeStatus.COMPUTED:
        print(f"  execution_count: {len(executions.value.executions)}")
    print(f"  variants: {variants.status.value}")
    if variants.status is ComputeStatus.COMPUTED:
        print(f"  variant_count: {len(variants.value.variants)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
