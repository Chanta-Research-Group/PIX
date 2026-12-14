"""Bounded follow-up candidates, without actions or predicted effects."""

CANDIDATES = {
    "failure_rate": (
        "Segment errors by tool version before changing behavior.",
        "Compare matched workload and cancellation mix.",
    ),
    "repeat_rate": (
        "Inspect repeated requests for batching opportunities.",
        "Exclude intentional polling and distinct inputs.",
    ),
    "pending_rate": (
        "Recheck open calls after a fixed observation window.",
        "Exclude calls still running at the cut.",
    ),
    "missing_start_rate": (
        "Check source boundaries and event delivery.",
        "Exclude left-censored calls before comparing latency.",
    ),
    "retry_rate": (
        "Review explicit retry chains and backoff policy.",
        "Compare recovery and latency before reducing retries.",
    ),
    "mean_ms": (
        "Compare latency by tool version and workload.",
        "Hold workload and timing coverage constant.",
    ),
}


def recommend(result):
    if result.status != "supported":
        return ()
    candidate, guard = CANDIDATES[result.rule.metric]
    return (
        {
            "finding_id": result.id,
            "candidate": candidate,
            "guard": guard,
            "recheck": result.rule.metric,
            "effect": "unknown",
        },
    )
