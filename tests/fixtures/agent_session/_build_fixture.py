"""Build the synthetic two-agent session OCEL (development helper, not a test)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pix.ocel.build import build
from pix.ocel.export import export_ocel
from pix.ocel.model import (
    E2O,
    O2O,
    Attribute,
    Event,
    EventAttr,
    EventType,
    Object,
    ObjectType,
    ValueType,
)

ORIGIN = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)

S01 = "sess_00000000000000000000000000000001"
S02 = "sess_00000000000000000000000000000002"
S03 = "sess_00000000000000000000000000000003"
S04 = "sess_00000000000000000000000000000004"
S05 = "sess_00000000000000000000000000000005"
S06 = "sess_00000000000000000000000000000006"
S07 = "sess_00000000000000000000000000000007"
S08 = "sess_00000000000000000000000000000008"

AGENT_A = "agent-a"
AGENT_B = "agent-b"
ORG = "org-1"
TERM_A = "boot-1::term-a"
TERM_B = "boot-1::term-b"
WORKTREE = "worktree-w1"
PERSONA = "00000000-0000-4000-8000-000000000001"


def _links(
    eid: str,
    session: str,
    agent: str,
    terminal: str,
    *,
    worktree: bool = False,
    persona: bool = False,
) -> tuple[E2O, ...]:
    out = [
        E2O(eid, session, "subject"),
        E2O(eid, agent, "actor"),
        E2O(eid, terminal, "source"),
        E2O(eid, ORG, "host"),
    ]
    if worktree:
        out.append(E2O(eid, WORKTREE, "workspace"))
    if persona:
        out.append(E2O(eid, PERSONA, "binding"))
    return tuple(out)


def _event(
    eid: str,
    activity: str,
    offset_seconds: int,
    session: str,
    agent: str,
    terminal: str,
    attrs: tuple[EventAttr, ...] = (),
    *,
    worktree: bool = False,
    persona: bool = False,
) -> tuple[Event, tuple[E2O, ...]]:
    time = ORIGIN + timedelta(seconds=offset_seconds)
    event = Event(eid, activity, time, attrs)
    e2o = _links(eid, session, agent, terminal, worktree=worktree, persona=persona)
    return event, e2o


def synthetic_rows() -> list[
    tuple[str, str, int, str, str, str, tuple[EventAttr, ...], dict]
]:
    blocked = (
        EventAttr("blocked_kind", "permission"),
        EventAttr("status_source", "agent-reported"),
    )
    resumed = (EventAttr("resume_source", "kind-default"),)
    rows: list[tuple[str, str, int, str, str, str, tuple[EventAttr, ...], dict]] = []
    # Session 1: work, permission block, resume, done, queued prompt, idle, delivered
    for eid, act, off in (
        ("ev-s01-001", "session_started", 0),
        ("ev-s01-002", "status_unknown", 0),
        ("ev-s01-003", "status_working", 1),
        ("ev-s01-004", "status_blocked", 5),
        ("ev-s01-005", "status_working", 10),
        ("ev-s01-006", "status_done", 15),
        ("ev-s01-007", "prompt_queued", 16),
        ("ev-s01-008", "status_idle", 20),
        ("ev-s01-009", "prompt_delivered", 21),
        ("ev-s01-010", "status_cleared", 22),
    ):
        attrs = blocked if act == "status_blocked" else ()
        persona = act == "session_started"
        rows.append(
            (
                eid,
                act,
                off,
                S01,
                AGENT_A,
                TERM_A,
                attrs,
                {"persona": persona, "worktree": True},
            )
        )
    # Session 2: interrupted while working
    for eid, act, off in (
        ("ev-s02-001", "session_started", 300),
        ("ev-s02-002", "status_unknown", 300),
        ("ev-s02-003", "status_working", 301),
        ("ev-s02-004", "session_interrupted", 330),
    ):
        rows.append((eid, act, off, S02, AGENT_B, TERM_B, (), {}))
    # Session 3: resumed from 2, completes with idle
    for eid, act, off in (
        ("ev-s03-001", "session_resumed", 600),
        ("ev-s03-002", "status_working", 601),
        ("ev-s03-003", "status_blocked", 605),
        ("ev-s03-004", "status_working", 610),
        ("ev-s03-005", "status_done", 620),
        ("ev-s03-006", "status_idle", 625),
        ("ev-s03-007", "session_exited", 630),
    ):
        attrs = (
            blocked
            if act == "status_blocked"
            else resumed
            if act == "session_resumed"
            else ()
        )
        rows.append((eid, act, off, S03, AGENT_B, TERM_B, attrs, {}))
    # Session 4: unknown window
    for eid, act, off in (
        ("ev-s04-001", "session_started", 900),
        ("ev-s04-002", "status_unknown", 900),
        ("ev-s04-003", "status_working", 910),
        ("ev-s04-004", "session_exited", 920),
    ):
        rows.append((eid, act, off, S04, AGENT_A, TERM_A, (), {}))
    # Session 5: error exit
    for eid, act, off in (
        ("ev-s05-001", "session_started", 1200),
        ("ev-s05-002", "status_working", 1201),
        ("ev-s05-003", "status_error", 1205),
        ("ev-s05-004", "session_exited", 1206),
    ):
        rows.append((eid, act, off, S05, AGENT_A, TERM_A, (), {}))
    # Session 6: queued prompt and unknown delivery
    for eid, act, off in (
        ("ev-s06-001", "session_started", 1500),
        ("ev-s06-002", "status_working", 1501),
        ("ev-s06-003", "status_idle", 1510),
        ("ev-s06-004", "prompt_queued", 1511),
        ("ev-s06-005", "prompt_delivery_unknown", 1512),
        ("ev-s06-006", "session_exited", 1520),
    ):
        rows.append((eid, act, off, S06, AGENT_B, TERM_B, (), {}))
    # Session 7: discarded
    for eid, act, off in (
        ("ev-s07-001", "session_started", 1800),
        ("ev-s07-002", "session_discarded", 1805),
    ):
        rows.append((eid, act, off, S07, AGENT_A, TERM_A, (), {"worktree": False}))
    for eid, act, off in (
        ("ev-s08-001", "session_started", 2100),
        ("ev-s08-002", "session_resume_failed", 2101),
        ("ev-s08-003", "session_exited", 2102),
    ):
        rows.append((eid, act, off, S08, AGENT_B, TERM_B, (), {}))
    return rows


def build_ocel():
    rows = synthetic_rows()
    events: list[Event] = []
    e2o: list[E2O] = []
    for eid, act, off, sess, agent, term, attrs, opts in rows:
        event, links = _event(
            eid,
            act,
            off,
            sess,
            agent,
            term,
            attrs,
            worktree=opts.get("worktree", False),
            persona=opts.get("persona", False),
        )
        events.append(event)
        e2o.extend(links)

    event_types = (
        EventType("session_started"),
        EventType("session_exited"),
        EventType("session_interrupted"),
        EventType(
            "session_resumed",
            (Attribute("resume_source", ValueType.STRING),),
        ),
        EventType("session_discarded"),
        EventType("session_resume_failed"),
        EventType("status_cleared"),
        EventType(
            "status_blocked",
            (
                Attribute("blocked_kind", ValueType.STRING),
                Attribute("status_source", ValueType.STRING),
            ),
        ),
        EventType("status_working"),
        EventType("status_done"),
        EventType("status_idle"),
        EventType("status_error"),
        EventType("status_unknown"),
        EventType("prompt_queued"),
        EventType("prompt_delivered"),
        EventType("prompt_delivery_unknown"),
    )

    objects = (
        Object(S01, "session"),
        Object(S02, "session"),
        Object(S03, "session"),
        Object(S04, "session"),
        Object(S05, "session"),
        Object(S06, "session"),
        Object(S07, "session"),
        Object(S08, "session"),
        Object(AGENT_A, "agent"),
        Object(AGENT_B, "agent"),
        Object(ORG, "org"),
        Object(TERM_A, "terminal"),
        Object(TERM_B, "terminal"),
        Object(WORKTREE, "worktree"),
        Object(PERSONA, "persona"),
    )
    o2o = (O2O(S03, S02, "resumed_from"),)
    result = build(
        event_types=event_types,
        object_types=(
            ObjectType("session"),
            ObjectType("agent"),
            ObjectType("org"),
            ObjectType("terminal"),
            ObjectType("worktree"),
            ObjectType("persona"),
        ),
        events=events,
        objects=objects,
        e2o=e2o,
        o2o=o2o,
    )
    if not result.valid:
        raise RuntimeError(result.report.issues)
    return result.ocel


def main() -> None:
    ocel = build_ocel()
    target = Path(__file__).with_name("two_agents.ocel.json")
    export_ocel(ocel, target, format="json", overwrite=True)
    print(f"wrote {target} ({len(ocel.events)} events)")


if __name__ == "__main__":
    main()
