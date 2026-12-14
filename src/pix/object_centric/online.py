"""Single-writer incremental OCDFG counts and bounded joint prefix queries."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace

from pix.compute.context import ComputationContext
from pix.compute.object_conformance import align_object_log, align_object_prefix
from pix.ocel import OCEL, Event, build


@dataclass(frozen=True)
class Edge:
    object_type: str
    source: str
    target: str
    occurrences: int
    unique_objects: int
    event_pairs: int


class ObjectMonitor:
    """Fixed universe. Strict per-object time. Retain facts for exact cut queries."""

    def __init__(self, base: OCEL, *, object_types=None):
        ComputationContext(base)
        self._base = replace(base, events=(), e2o=(), import_info=None)
        self._objects = {o.id: o for o in base.objects}
        self._selected = (
            frozenset(object_types)
            if object_types is not None
            else frozenset(t.name for t in base.object_types)
        )
        if not self._selected or self._selected - {t.name for t in base.object_types}:
            raise ValueError("invalid object type selection")
        self._events = {}
        self._last = {}
        self._counts = Counter()
        self._seen = defaultdict(set)
        self._pairs = Counter()
        links = defaultdict(list)
        for r in base.e2o:
            links[r.event].append(r)
        for e in sorted(base.events, key=lambda e: e.time):
            self.ingest(e, links[e.id])

    def ingest(self, event: Event, relations) -> bool:
        refs = tuple(sorted(relations, key=lambda r: (r.event, r.object, r.qualifier)))
        if event.id in self._events:
            if self._events[event.id] == (event, refs):
                return False
            raise ValueError("conflicting event ID")
        ids = {r.object for r in refs}
        if any(r.event != event.id or r.object not in self._objects for r in refs):
            raise ValueError("unknown reference")
        fragment = build(
            event_types=self._base.event_types,
            object_types=self._base.object_types,
            objects=[self._objects[i] for i in ids],
            events=[event],
            e2o=refs,
        )
        if not fragment.valid:
            raise ValueError("invalid event fragment")
        ids = {i for i in ids if self._objects[i].type in self._selected}
        edges = []
        for i in ids:
            old = self._last.get(i)
            if old:
                if event.time <= old.time:
                    raise ValueError("ambiguous or late object event")
                edges.append(((self._objects[i].type, old.type, event.type), i, old.id))
        # The new event ID is unique, so deduplicate predecessor pairs locally.
        for edge, i, _ in edges:
            self._counts[edge] += 1
            self._seen[edge].add(i)
        for edge, _ in {(k, prev) for k, _, prev in edges}:
            self._pairs[edge] += 1
        for i in ids:
            self._last[i] = event
        self._events[event.id] = (event, refs)
        return True

    def edges(self) -> tuple[Edge, ...]:
        return tuple(
            Edge(*k, n, len(self._seen[k]), self._pairs[k])
            for k, n in sorted(self._counts.items())
        )

    def checkpoint(self) -> OCEL:
        b = self._base
        log = build(
            event_types=b.event_types,
            object_types=b.object_types,
            objects=b.objects,
            o2o=b.o2o,
            events=[e for e, _ in self._events.values()],
            e2o=[r for _, refs in self._events.values() for r in refs],
        ).ocel
        if log is None:
            raise ValueError("invalid checkpoint")
        return log

    def alignment(self, net, spec, *, closed=False):
        """Recompute the joint search on demand. Close is a query, not a mutation."""
        if type(closed) is not bool:
            raise TypeError("closed must be bool")
        operator = align_object_log if closed else align_object_prefix
        return operator(self.checkpoint(), net, spec)
