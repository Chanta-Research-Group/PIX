"""Compare matched tool cohorts with explicit denominator checks."""

from .findings import finding
from .rules import METRICS


def evaluate(current, rule, baseline=None):
    if baseline and (current.server, current.tool) != (baseline.server, baseline.tool):
        raise ValueError("mismatched tool cohorts")
    numerator, denominator = METRICS[rule.metric]

    def value(row):
        if row is None or getattr(row, denominator) < rule.minimum:
            return None
        n = getattr(row, numerator)
        return n if rule.metric == "mean_ms" else n / getattr(row, denominator)

    observed, previous = value(current), value(baseline)
    difference = None if observed is None or previous is None else observed - previous
    test = difference if rule.delta else observed
    status = (
        "insufficient"
        if test is None
        else "supported"
        if test > rule.threshold
        else "within_limit"
    )
    return finding(rule, current, baseline, observed, previous, difference, status)


def compare(rows, rule, baseline=()):
    before = {(m.server, m.tool): m for m in baseline}
    return tuple(evaluate(m, rule, before.get((m.server, m.tool))) for m in rows)
