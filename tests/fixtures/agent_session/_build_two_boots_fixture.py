"""Minimal two-boot fixture: reused wire terminal id, distinct OCEL terminal objects."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pix.ocel.build import build
from pix.ocel.export import export_ocel
from pix.ocel.model import E2O, Event, EventType, Object, ObjectType

ORIGIN = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)

BOOT1_TERM = "boot-1::term-shared"
BOOT2_TERM = "boot-2::term-shared"
S_A = "sess_0000000000000000000000000000000a"
S_B = "sess_0000000000000000000000000000000b"
ORG = "org-1"
AGENT = "agent-a"


def build_ocel():
    def links(eid: str, session: str, terminal: str) -> tuple[E2O, ...]:
        return (
            E2O(eid, session, "subject"),
            E2O(eid, AGENT, "actor"),
            E2O(eid, terminal, "source"),
            E2O(eid, ORG, "host"),
        )

    rows = (
        ("ev-b1-01", "session_started", S_A, BOOT1_TERM),
        ("ev-b1-02", "status_working", S_A, BOOT1_TERM),
        ("ev-b2-01", "session_started", S_B, BOOT2_TERM),
        ("ev-b2-02", "status_working", S_B, BOOT2_TERM),
    )
    events = []
    e2o = []
    for index, (eid, activity, session, terminal) in enumerate(rows):
        events.append(Event(eid, activity, ORIGIN + timedelta(seconds=index)))
        e2o.extend(links(eid, session, terminal))

    result = build(
        event_types=(EventType("session_started"), EventType("status_working")),
        object_types=(
            ObjectType("session"),
            ObjectType("agent"),
            ObjectType("org"),
            ObjectType("terminal"),
        ),
        events=events,
        objects=(
            Object(S_A, "session"),
            Object(S_B, "session"),
            Object(AGENT, "agent"),
            Object(ORG, "org"),
            Object(BOOT1_TERM, "terminal"),
            Object(BOOT2_TERM, "terminal"),
        ),
        e2o=e2o,
    )
    if not result.valid:
        raise RuntimeError(result.report.issues)
    return result.ocel


def main() -> None:
    path = Path(__file__).with_name("two_boots_terminal_scope.ocel.json")
    export_ocel(build_ocel(), path, format="json", overwrite=True)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
