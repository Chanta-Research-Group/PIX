import json

import pytest

from pix.compute.recovery import measure_attempts
from pix.intelligence.diagnostics import compare
from pix.intelligence.recommendations import recommend
from pix.intelligence.rules import Rule
from pix.mcp.call_log import import_calls
from pix.mcp.tools import PixToolbox


def row(n, call, state, **kw):
    return json.dumps(
        dict(
            event_id=str(n),
            client_id="pc",
            session_id="s",
            task_id="t",
            server_id="server",
            tool_name="search",
            call_id=call,
            activity="tool_" + state,
            timestamp=f"2026-01-01T00:00:0{n}Z",
        )
        | kw
    )


SAMPLE = [
    row(1, "a", "started"),
    row(2, "a", "timeout"),
    row(3, "b", "started", retry_of="a"),
    row(5, "b", "completed", retry_of="a"),
]


def test_explicit_retry_evidence_and_baseline():
    log = import_calls(SAMPLE)
    assert log == import_calls(reversed(SAMPLE + SAMPLE))
    assert len(log.ocel.o2o) == 1
    (m,) = measure_attempts(log)
    assert (m.retries, m.recovered, m.failed_chains, m.mean_ms, m.repeated_tasks) == (
        1,
        1,
        1,
        1500,
        1,
    )
    base = measure_attempts(
        import_calls([row(1, "a", "started"), row(2, "a", "completed")])
    )
    rule = Rule("failure_rate", 0.2, 1, True)
    (f,) = compare([m], rule, base)
    assert f.difference == 0.5 and recommend(f)[0]["finding_id"] == f.id
    assert not recommend(compare([m], rule)[0])
    assert not recommend(compare([m], Rule("failure_rate", 0.5, 1))[0])
    assert compare([m], Rule("failure_rate", 0.2, 3))[0].status == "insufficient"
    assert f.id != compare([m], Rule("failure_rate", 0.3, 1, True), base)[0].id


def test_pending_and_incomplete():
    (m,) = measure_attempts(import_calls(SAMPLE[1:3]))
    assert (m.pending, m.missing_start, m.timed, m.mean_ms, m.unresolved) == (
        1,
        1,
        0,
        None,
        1,
    )
    assert compare([m], Rule("mean_ms", 1, 1))[0].status == "insufficient"


@pytest.mark.parametrize(
    "lines",
    [
        [row(0, "a", "started", arguments="secret")],
        SAMPLE + [row(2, "a", "completed")],
        SAMPLE + [row(6, "b", "failed", retry_of="a")],
        [row(0, "b", "started", retry_of="unknown")],
        [row(3, "a", "started"), row(2, "a", "completed")],
        [row(1, "a", "started", timestamp="2026-01-01T12:00:00")],
        SAMPLE[:2] + [row(1, "b", "started", event_id="x", retry_of="a")],
        [
            row(1, "a", "started", retry_of="a"),
            row(2, "a", "failed", retry_of="a", timestamp="2026-01-01T00:00:01Z"),
        ],
    ],
)
def test_invalid(lines):
    with pytest.raises(ValueError):
        import_calls(lines)


def test_agent_tools(tmp_path):
    (tmp_path / "attempts.jsonl").write_text("\n".join(SAMPLE))
    box = PixToolbox([tmp_path])
    h = box.open_calls("attempts.jsonl")["handle"]
    assert box.analyze_recovery(h)["rows"][0]["recovered"] == 1
    assert box.diagnose(h, "retry_rate", 0, 1)["candidates"]
    assert box.object_performance(h)["summaries"]
    assert box.discover_ocdfg(h, ["ToolCall"])["status"] == "computed"
    assert box.open_calls("../outside")["status"] == "error"
    assert (
        box.export(h, "attempts.jsonl", overwrite=True)["error"]["code"] == "protected"
    )


def test_task_paths_refuse_ties_and_incomplete_input():
    from pix.mcp.call_log import task_paths

    tied = [row(1, "a", "started"), row(1, "b", "started", event_id="two")]
    for bad in (tied, [row(2, "b", "completed")]):
        with pytest.raises(ValueError):
            task_paths(import_calls(bad))
    t = task_paths(import_calls(SAMPLE)).traces[0]
    assert [json.loads(e.activity) for e in t.events] == [["server", "search"]] * 2


def test_cohorts_and_limits(tmp_path):
    base = [row(0, "z", "started"), row(1, "z", "completed")]
    other = [row(6, "x", "started", tool_name="read")]
    box = PixToolbox([tmp_path])

    def opened(name, rows):
        (tmp_path / name).write_text("\n".join(rows))
        return box.open_calls(name)["handle"]

    a, b = opened("a", base), opened("b", SAMPLE + other)
    r = box.diagnose(b, "failure_rate", 0.2, 1, a, True)
    assert sorted(x["status"] for x in r["findings"]) == ["insufficient", "supported"]
    assert len(r["candidates"]) == 1
    assert box.analyze_recovery(b, max_items=1)["truncated"]
    assert box.diagnose(a, "retry_rate", 0, 1, b)["baseline_only"] == 1
    assert box.diagnose(a, "retry_rate", 0, 1, delta=True)["status"] == "invalid_input"
    assert box.diagnose(a, "retry_rate", 1.1, 1)["status"] == "invalid_input"
    assert box.diagnose(a, "unknown", 0, 1)["status"] == "invalid_input"


def test_drift_and_handover(tmp_path):
    (tmp_path / "data.csv").write_text(
        "case,activity\n"
        + "".join(f"{i},{a}\n" for i in range(12) for a in ("AB" if i < 6 else "BA"))
    )
    box = PixToolbox([tmp_path])
    handle = box.open_log("data.csv", case_column="case", activity_column="activity")[
        "handle"
    ]
    assert box.drift(handle, 2, 2)["status"] == "computed"
    from datetime import datetime, timezone

    from pix.ocel import E2O, Event, EventType, Object, ObjectType, build

    e, f = (
        Event(i, "handover", datetime(2025, 1, n, tzinfo=timezone.utc))
        for n, i in enumerate(["send", "receive"], 1)
    )
    log = build(
        objects=[Object("a", "actor"), Object("b", "actor"), Object("m", "message")],
        object_types=[ObjectType("actor"), ObjectType("message")],
        events=[e, f],
        event_types=[EventType("handover")],
        e2o=[
            E2O("send", "m", "sent"),
            E2O("send", "a", "sender"),
            E2O("receive", "m", "received"),
            E2O("receive", "b", "receiver"),
        ],
    ).ocel
    entry = box._store("ocel", log, {})
    assert box.handover(entry.handle, "actor", "message")["edges"][0]["link_count"] == 1


def test_tool_start_view(tmp_path):
    lines = SAMPLE + [row(6, "c", "started", tool_name="write")]
    (tmp_path / "calls.jsonl").write_text("\n".join(lines))
    box = PixToolbox([tmp_path])
    opened = box.open_calls("calls.jsonl", tool_starts=True)
    assert opened["events"] == 3
    h = opened["handle"]
    graph = box.discover_ocdfg(h, ["Task"])["graphs"][0]
    assert {e["target"] for e in graph["edges"]} == {
        '["server","search"]',
        '["server","write"]',
    }
    assert box.analyze_recovery(h)["rows"][0]["recovered"] == 1
    assert box.open_calls("calls.jsonl")["events"] == 5
