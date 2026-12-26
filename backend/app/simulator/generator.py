from __future__ import annotations

import random

from app.simulator.engine import DeliveryOutcome

# Weighted T20 delivery outcomes producing realistic scores, extras, and wickets.
_WEIGHTED_OUTCOMES: list[tuple[int, DeliveryOutcome]] = [
    (28, DeliveryOutcome(runs_off_bat=0)),
    (26, DeliveryOutcome(runs_off_bat=1)),
    (11, DeliveryOutcome(runs_off_bat=2)),
    (2, DeliveryOutcome(runs_off_bat=3)),
    (12, DeliveryOutcome(runs_off_bat=4)),
    (5, DeliveryOutcome(runs_off_bat=6)),
    (4, DeliveryOutcome(extras_type="WD", extras_runs=1)),
    (1, DeliveryOutcome(extras_type="WD", extras_runs=2)),
    (2, DeliveryOutcome(extras_type="NB", extras_runs=1, runs_off_bat=0)),
    (1, DeliveryOutcome(extras_type="NB", extras_runs=1, runs_off_bat=4)),
    (1, DeliveryOutcome(extras_type="B", extras_runs=1)),
    (1, DeliveryOutcome(extras_type="B", extras_runs=4)),
    (2, DeliveryOutcome(extras_type="LB", extras_runs=1)),
    (1, DeliveryOutcome(extras_type="LB", extras_runs=2)),
    (1, DeliveryOutcome(is_wicket=True, dismissal_type="bowled")),
    (2, DeliveryOutcome(is_wicket=True, dismissal_type="caught")),
    (1, DeliveryOutcome(is_wicket=True, dismissal_type="lbw")),
    (1, DeliveryOutcome(is_wicket=True, dismissal_type="run_out", dismissed_role="non_striker")),
]

_POPULATION = [item[1] for item in _WEIGHTED_OUTCOMES]
_WEIGHTS = [item[0] for item in _WEIGHTED_OUTCOMES]


def next_deterministic_outcome(match_seed: int, next_seq: int) -> DeliveryOutcome:
    """Derive a deterministic outcome from `(match_seed, next_seq)`.

    Using a per-delivery local RNG means restarts never alter future sequence outcomes
    and no global `random` state is touched.
    """
    rng = random.Random(f"{match_seed}:{next_seq}")
    return rng.choices(_POPULATION, weights=_WEIGHTS, k=1)[0]
