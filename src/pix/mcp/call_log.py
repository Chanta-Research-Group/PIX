"""Strict local mcp-calls/1 JSONL -> validated OCEL and paired attempts."""

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from pix.contracts.calls import Attempt, identity
from pix.ocel.build import build
from pix.ocel.model import (
    E2O,
    O2O,
    OCEL,
    Attribute,
    Event,
    EventAttr,
    EventType,
    Object,
    ObjectType,
    ValueType,
)

REQUIRED = {
    "event_id",
    "timestamp",
    "client_id",
    "session_id",
    "server_id",
    "call_id",
    "tool_name",
    "activity",
}
OPTIONAL = {"task_id", "retry_of", "agent_id", "model_id", "tool_version"}
STATES = {
    "tool_started",
    "tool_completed",
    "tool_failed",
    "tool_timeout",
    "tool_cancelled",
}


@dataclass(frozen=True)
class CallLog:
    ocel: OCEL
    attempts: tuple[Attempt, ...]
    source: str


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate field")
    return dict(pairs)


def _row(line):
    row = json.loads(line, object_pairs_hook=_unique)
    if not isinstance(row, dict) or not REQUIRED <= row.keys() <= REQUIRED | OPTIONAL:
        raise ValueError("unexpected or missing field")
    if any(
        not isinstance(v, str) or not v.strip() or len(v) > 256 for v in row.values()
    ):
        raise ValueError("expected nonempty strings up to 256 characters")
    if row["activity"] not in STATES:
        raise ValueError("unknown activity")
    stamp = row["timestamp"]
    dt = datetime.fromisoformat(
        stamp.removesuffix("Z") + "+00:00" if stamp.endswith("Z") else stamp
    )
    if dt.tzinfo is None:
        raise ValueError("timestamp requires UTC offset")
    row["timestamp"] = dt.astimezone(timezone.utc).isoformat()
    return row


def import_calls(lines, *, tool_starts=False):
    records = {}
    for i, line in enumerate(lines, 1):
        try:
            row = _row(line)
        except (ValueError, OverflowError, RecursionError) as exc:
            raise ValueError(f"invalid mcp-calls/1 row {i}") from exc
        if records.setdefault(row["event_id"], row) != row:
            raise ValueError("conflicting event ID")
    if not records:
        raise ValueError("empty log")
    objects = {}
    links = []
    events = []
    groups = {}
    relations = set()

    def obj(kind, *ids):
        key = kind + ":" + identity(ids)
        objects.setdefault(key, Object(key, kind))
        return key

    for eid, r in sorted(records.items()):
        client, session, server, tool = (
            r[k] for k in ("client_id", "session_id", "server_id", "tool_name")
        )
        scope = (client, session, server)
        key = obj("ToolCall", *scope, r["call_id"])
        retry = obj("ToolCall", *scope, r["retry_of"]) if "retry_of" in r else None
        if retry:
            relations.add(O2O(key, retry, "retry_of"))
        task = obj("Task", client, session, r["task_id"]) if "task_id" in r else None
        refs = {
            "client": obj("Client", client),
            "session": obj("Session", client, session),
            "server": obj("MCPServer", server),
            "tool": obj("Tool", server, tool),
            "attempt": key,
        }
        if task:
            refs["task"] = task
        for field, kind in (
            ("agent_id", "Agent"),
            ("model_id", "Model"),
            ("tool_version", "ToolVersion"),
        ):
            if field in r:
                refs[field] = (
                    obj(kind, server, tool, r[field])
                    if field == "tool_version"
                    else obj(kind, r[field])
                )
        meta = (server, tool, task, retry, tuple(sorted(refs.items())))
        previous, pair = groups.setdefault(key, (meta, {}))
        slot = "start" if r["activity"] == "tool_started" else "end"
        if previous != meta or slot in pair:
            raise ValueError("inconsistent metadata or duplicate lifecycle phase")
        dt = datetime.fromisoformat(r["timestamp"])
        pair[slot] = (dt, r["activity"])
        if tool_starts and slot != "start":
            continue
        activity = (
            json.dumps([server, tool], ensure_ascii=False, separators=(",", ":"))
            if tool_starts
            else r["activity"]
        )
        event = "event:" + identity(eid)
        events.append(
            Event(
                event,
                activity,
                dt,
                (EventAttr("tool_name", tool), EventAttr("server_id", server)),
            )
        )
        links.extend(E2O(event, target, role) for role, target in refs.items())
    attempts = {}
    for key, ((server, tool, task, retry, _), pair) in sorted(groups.items()):
        start = pair.get("start", (None, None))[0]
        end, outcome = pair.get("end", (None, "pending"))
        if start and end and start > end:
            raise ValueError("negative duration")
        attempts[key] = Attempt(key, tool, server, task, start, end, outcome, retry)
    parents = set()
    for a in attempts.values():
        if a.retry_of is None:
            continue
        p = attempts.get(a.retry_of)
        if (
            not p
            or p.tool != a.tool
            or p.task != a.task
            or p.outcome not in ("tool_failed", "tool_timeout")
            or a.start is None
            or a.start < p.end
            or p.key in parents
        ):
            raise ValueError("retry requires one earlier failed attempt in same scope")
        parents.add(p.key)
    seen = set()
    for key in attempts.keys() - parents:
        while key:
            seen.add(key)
            key = attempts[key].retry_of
    if len(seen) != len(attempts):
        raise ValueError("cyclic retry")
    attrs = (
        Attribute("tool_name", ValueType.STRING),
        Attribute("server_id", ValueType.STRING),
    )
    if tool_starts and not events:
        raise ValueError("tool_starts requires observed starts")
    types = {e.type for e in events} if tool_starts else STATES
    result = build(
        event_types=[EventType(s, attrs) for s in sorted(types)],
        object_types=[
            ObjectType(k) for k in sorted({o.type for o in objects.values()})
        ],
        objects=objects.values(),
        events=events,
        e2o=links,
        o2o=relations,
    )
    if result.ocel is None:
        raise ValueError("invalid OCEL relations")
    return CallLog(
        result.ocel,
        tuple(attempts.values()),
        identity(
            ["mcp-calls/1/tool-starts" if tool_starts else "mcp-calls/1", records]
        ),
    )


def task_paths(log: CallLog):
    """Observed tool starts per task. No inferred task boundaries or tie breaks."""
    from collections import defaultdict

    from pix.event_log.model import CaseAttribute, CaseEvent, CaseLog, CaseTrace

    groups = defaultdict(list)
    for a in log.attempts:
        if not a.task or not a.start:
            raise ValueError(
                "task paths require task_id and observed start on every attempt"
            )
        groups[a.task].append(a)
    traces = []
    for task, rows in groups.items():
        if len({a.start for a in rows}) != len(rows):
            raise ValueError("ambiguous within-task start order")
        events = tuple(
            CaseEvent(
                a.key,
                (
                    CaseAttribute(
                        "concept:name",
                        "string",
                        json.dumps(
                            [a.server, a.tool],
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                    ),
                    CaseAttribute("time:timestamp", "date", a.start),
                    CaseAttribute("outcome", "string", a.outcome),
                ),
            )
            for a in sorted(rows, key=lambda r: r.start)
        )
        traces.append(CaseTrace(task, events))
    return CaseLog(
        tuple(
            sorted(
                traces,
                key=lambda t: (t.events[0].attribute("time:timestamp").value, t.id),
            )
        )
    )
