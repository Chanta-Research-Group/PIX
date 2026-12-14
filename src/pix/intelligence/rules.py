"""Explicit thresholds. No implicit business defaults."""

from dataclasses import dataclass
from math import isfinite

METRICS = {
    "failure_rate": ("failures", "completed"),
    "repeat_rate": ("repeated_tasks", "tasks"),
    "pending_rate": ("pending", "attempts"),
    "missing_start_rate": ("missing_start", "attempts"),
    "retry_rate": ("retries", "attempts"),
    "mean_ms": ("mean_ms", "timed"),
}


@dataclass(frozen=True)
class Rule:
    metric: str
    threshold: float
    minimum: int
    delta: bool = False

    def __post_init__(self):
        if (
            self.metric not in METRICS
            or type(self.minimum) is not int
            or self.minimum < 1
            or type(self.delta) is not bool
        ):
            raise ValueError("invalid metric, minimum or delta mode")
        if (
            type(self.threshold) not in (int, float)
            or not isfinite(self.threshold)
            or self.threshold < 0
            or (self.metric != "mean_ms" and self.threshold > 1)
        ):
            raise ValueError("invalid threshold")
