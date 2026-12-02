"""B1 weighted scheduling score."""

from math import isfinite


WAIT_REFERENCE_TICKS = 4


def score_candidate(urgency: int, cumulative_ready_wait: int, weight: float) -> float:
    """Return the B1 score for one ready candidate.

    S = w * U + (1 - w) * min(W / 4, 1)
    """
    if isinstance(urgency, bool) or not isinstance(urgency, int) or urgency not in (0, 1):
        raise ValueError("urgency must be the integer 0 or 1")

    if (
        isinstance(cumulative_ready_wait, bool)
        or not isinstance(cumulative_ready_wait, int)
        or cumulative_ready_wait < 0
    ):
        raise ValueError("cumulative_ready_wait must be a non-negative integer number of ticks")

    if isinstance(weight, bool) or not isinstance(weight, (int, float)):
        raise ValueError("weight must be a finite number in [0, 1]")
    if not isfinite(weight) or not 0 <= weight <= 1:
        raise ValueError("weight must be a finite number in [0, 1]")

    normalized_wait = min(cumulative_ready_wait / WAIT_REFERENCE_TICKS, 1.0)
    return weight * urgency + (1 - weight) * normalized_wait
