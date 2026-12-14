"""Compare explicit linear retry chains, never infer retries from repetition."""

from collections import Counter, defaultdict
from statistics import mean

from pix.contracts.calls import Measures


def measure_attempts(log):
    groups = defaultdict(list)
    for a in log.attempts:
        groups[a.server, a.tool].append(a)
    return tuple(
        _measure(log.source, *key, rows) for key, rows in sorted(groups.items())
    )


def _measure(source, server, tool, rows):
    failed = {"tool_failed", "tool_timeout"}
    successor = {a.retry_of: a for a in rows if a.retry_of}
    roots = [a for a in rows if not a.retry_of and a.outcome in failed]
    ends = Counter()
    for a in roots:
        while a.key in successor:
            a = successor[a.key]
        ends[a.outcome] += 1
    tasks = Counter(a.task for a in rows if a.task)
    durations = [
        (a.end - a.start).total_seconds() * 1000 for a in rows if a.start and a.end
    ]
    pending = sum(a.end is None for a in rows)
    return Measures(
        source,
        server,
        tool,
        len(rows),
        len(rows) - pending,
        sum(a.outcome in failed for a in rows),
        pending,
        sum(a.start is None for a in rows),
        len(successor),
        len(roots),
        ends["tool_completed"],
        ends["pending"],
        len(durations),
        mean(durations) if durations else None,
        len(tasks),
        sum(n > 1 for n in tasks.values()),
    )
