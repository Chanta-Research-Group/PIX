"""Non-destructive OCDFG slices. Never infer a shortcut across a hidden edge."""

from dataclasses import dataclass

from pix.contracts.analysis import OCDFGEdge, OCDFGTypeGraph


@dataclass(frozen=True)
class Focus:
    edges: tuple[OCDFGEdge, ...]
    eligible: int
    total_pairs: int
    shown_pairs: int
    total_objects: int
    shown_objects: int


def focus_edges(
    graph: OCDFGTypeGraph,
    *,
    top_outgoing: int | None = None,
    min_objects: int = 1,
    focus: str | None = None,
    keep_activities: tuple[str, ...] = (),
    remainder: bool = False,
) -> Focus:
    """Rank inside each source in this layer. Count support by distinct objects.

    Protected incident edges bypass ranking and minimum support. Focus limits
    the result to one-hop neighbors. Remainder returns the exact complement.
    """
    if (
        type(min_objects) is not int
        or min_objects < 1
        or (
            top_outgoing is not None
            and (type(top_outgoing) is not int or top_outgoing < 1)
        )
    ):
        raise ValueError("positive integer support and outgoing limit required")
    if (
        type(remainder) is not bool
        or not isinstance(keep_activities, tuple)
        or any(not isinstance(v, str) for v in keep_activities)
    ):
        raise ValueError("invalid focus options")
    protected = set(keep_activities)
    seen = {}
    shown = []
    ranked = sorted(
        graph.edges,
        key=lambda e: (-e.event_pair_count, e.source_activity, e.target_activity),
    )
    for e in ranked:
        source, target = e.source_activity, e.target_activity
        selected = source in protected or target in protected
        if not selected and e.unique_object_count >= min_objects:
            rank = seen.get(source, 0) + 1
            seen[source] = rank
            selected = top_outgoing is None or rank <= top_outgoing
        if focus is not None and focus not in (source, target):
            selected = False
        if selected != remainder:
            shown.append(e)

    def objects(edges):
        return len({w.object_id for e in edges for w in e.evidence})

    return Focus(
        tuple(shown),
        len(shown),
        sum(e.event_pair_count for e in ranked),
        sum(e.event_pair_count for e in shown),
        objects(ranked),
        objects(shown),
    )
