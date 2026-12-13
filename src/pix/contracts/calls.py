"""Immutable evidence for explicit MCP call attempts."""

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256


def identity(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + sha256(data.encode()).hexdigest()


@dataclass(frozen=True)
class Attempt:
    key: str
    tool: str
    server: str
    task: str | None
    start: datetime | None
    end: datetime | None
    outcome: str
    retry_of: str | None


@dataclass(frozen=True)
class Measures:
    source: str
    server: str
    tool: str
    attempts: int
    completed: int
    failures: int
    pending: int
    missing_start: int
    retries: int
    failed_chains: int
    recovered: int
    unresolved: int
    timed: int
    mean_ms: float | None
    tasks: int
    repeated_tasks: int
