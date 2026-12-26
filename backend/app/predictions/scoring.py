from __future__ import annotations

BUCKETS = ("0-5", "6-10", "11+")
BUCKET_INDEX: dict[str, int] = {"0-5": 0, "6-10": 1, "11+": 2}

POINTS_EXACT = 10
POINTS_ADJACENT = 3
POINTS_WRONG = 0


def bucket_for_runs(runs: int) -> str:
    """Map actual total runs in an over (including all extras) to its bucket."""
    if runs < 0:
        raise ValueError("Over runs cannot be negative.")
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> int:
    """Score a prediction against actual over runs.

    - Exact bucket (distance 0): 10 points
    - Adjacent bucket (distance 1): 3 points
    - Non-adjacent bucket (distance 2): 0 points
    """
    if predicted_bucket not in BUCKET_INDEX:
        raise ValueError(f"Unsupported prediction bucket: {predicted_bucket!r}")
    actual_bucket = bucket_for_runs(actual_runs)
    distance = abs(BUCKET_INDEX[predicted_bucket] - BUCKET_INDEX[actual_bucket])
    if distance == 0:
        return POINTS_EXACT
    if distance == 1:
        return POINTS_ADJACENT
    return POINTS_WRONG
