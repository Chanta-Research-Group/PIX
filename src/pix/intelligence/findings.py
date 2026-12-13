"""Evidence-bearing decisions over observations, never causal assertions."""

from dataclasses import asdict, dataclass

from pix.contracts.calls import Measures, identity

from .rules import Rule


@dataclass(frozen=True)
class Finding:
    id: str
    rule: Rule
    current: Measures
    baseline: Measures | None
    observed: float | None
    previous: float | None
    difference: float | None
    status: str
    causality: str = "not_established"


def finding(rule, current, baseline, observed, previous, difference, status):
    key = identity(
        [
            "pix.finding/1",
            asdict(rule),
            asdict(current),
            asdict(baseline) if baseline else None,
        ]
    )
    return Finding(key, rule, current, baseline, observed, previous, difference, status)
