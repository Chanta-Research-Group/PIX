"""Optional differential probe. Run each backend separately, compare JSON outputs."""

import json
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone


def normalized(op, children):
    if op in ("parallel", "xor"):
        children = sorted(children, key=str)
    return [op, children]


def pix_tree(t):
    if not t.children:
        return t.activity
    return normalized(t.operator, [pix_tree(c) for c in t.children])


def pm_tree(t):
    if not t.children:
        return t.label
    return normalized(
        {"->": "sequence", "X": "xor", "+": "parallel", "*": "loop"}.get(
            t.operator.value, t.operator.value
        ),
        [pm_tree(c) for c in t.children],
    )


def probe(backend, words):
    if backend == "pix":
        from pix.case_centric.alpha import discover_alpha
        from pix.case_centric.discovery import discover_dfg
        from pix.case_centric.heuristics import discover_heuristics
        from pix.case_centric.inductive import discover_inductive
        from pix.case_centric.statistics import measure_case_performance
        from pix.case_centric.trace_catalog import catalog_trace_variants
        from pix.event_log.model import CaseAttribute, CaseEvent, CaseLog, CaseTrace

        log = CaseLog(
            tuple(
                CaseTrace(
                    str(i),
                    tuple(
                        CaseEvent(
                            f"{i}-{j}",
                            (
                                CaseAttribute("concept:name", "string", a),
                                CaseAttribute(
                                    "time:timestamp",
                                    "date",
                                    datetime(2025, 1, 1, tzinfo=timezone.utc)
                                    + timedelta(seconds=i * 100 + j),
                                ),
                            ),
                        )
                        for j, a in enumerate(w)
                    ),
                )
                for i, w in enumerate(words)
            )
        )
        from pix.case_centric.tree_alignment import align_process_tree_dp
        from pix.contracts.discovery import ProcessTree

        model = ProcessTree(
            "sequence", children=tuple(ProcessTree("activity", a) for a in "ABC")
        )
        costs = [t.cost for t in align_process_tree_dp(log, model).value.traces]
        g = discover_dfg(log).value
        alpha = discover_alpha(log).value
        names = {t.id: t.activity for t in alpha.model.transitions}
        return dict(
            alignment=costs,
            alpha=sorted(
                [
                    sorted(names[t] for t in place.input_transition_ids),
                    sorted(names[t] for t in place.output_transition_ids),
                ]
                for place in alpha.maximal_places
            ),
            durations=sorted(
                t.duration_seconds for t in measure_case_performance(log).value.cases
            ),
            dependencies={
                d.source + d.target: round(d.measure, 10)
                for d in discover_heuristics(log).value.dependencies
            },
            start=dict(g.start_counts),
            end=dict(g.end_counts),
            dfg={e.source + e.target: e.count for e in g.edges},
            variants={
                "".join(v.activities): v.frequency
                for v in catalog_trace_variants(log).value.variants
            },
            tree=pix_tree(discover_inductive(log).value),
        )
    import pandas as pd

    data = pd.DataFrame(
        [
            dict(
                case=str(i),
                event_activity=a,
                event_timestamp=datetime(2025, 1, 1, tzinfo=timezone.utc)
                + timedelta(seconds=i * 100 + j),
            )
            for i, w in enumerate(words)
            for j, a in enumerate(w)
        ]
    )
    if backend == "ocpa":
        from ocpa.algo.util.util import project_log

        log = project_log(data, "case")
        return dict(
            variants=dict(Counter("".join(e["concept:name"] for e in t) for t in log))
        )
    import pm4py

    frame = pm4py.format_dataframe(
        data,
        case_id="case",
        activity_key="event_activity",
        timestamp_key="event_timestamp",
    )
    model = pm4py.parse_process_tree("->( 'A', 'B', 'C' )")
    net0, initial, final = pm4py.convert_to_petri_net(model)
    rows = pm4py.conformance_diagnostics_alignments(frame, net0, initial, final)
    costs = [
        sum(1 for a, b in row["alignment"] if a != b and None not in (a, b))
        for row in rows
    ]
    edges, start, end = pm4py.discover_dfg(frame)
    net, _, _ = pm4py.discover_petri_net_alpha(frame)
    heu = pm4py.discover_heuristics_net(frame)
    return dict(
        alignment=costs,
        alpha=sorted(
            [
                sorted(a.source.label for a in p.in_arcs),
                sorted(a.target.label for a in p.out_arcs),
            ]
            for p in net.places
            if p.in_arcs and p.out_arcs
        ),
        durations=sorted(pm4py.get_all_case_durations(frame)),
        dependencies={
            a + b: round(n, 10)
            for a, row in heu.dependency_matrix.items()
            for b, n in row.items()
        },
        start=dict(start),
        end=dict(end),
        dfg={a + b: n for (a, b), n in edges.items()},
        variants={
            "".join(k): v for k, v in pm4py.get_variants_as_tuples(frame).items()
        },
        tree=pm_tree(pm4py.discover_process_tree_inductive(frame)),
    )


if __name__ == "__main__":
    rng = random.Random(42)
    logs = [
        ["ABC", "ABC"],
        ["ABC", "ADC"],
        ["ABCD", "ACBD"],
        ["ABABC", "ABC"],
        ["A", "A", "A"],
        ["ABC", "AC"],
        ["ABC", "BAC", "ABC", "ABC"],
    ]
    logs.extend(
        [
            ["".join(rng.choices("ABCD", k=rng.randint(1, 8))) for _ in range(10)]
            for _ in range(20)
        ]
    )
    assert sys.argv[1] in {"pix", "pm4py", "ocpa"}
    print(
        json.dumps([probe(sys.argv[1], w) for w in logs], sort_keys=True, default=int)
    )
