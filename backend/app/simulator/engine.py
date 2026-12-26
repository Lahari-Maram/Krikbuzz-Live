from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.models.ball import Ball
from app.models.match import Match

ExtrasType = Literal["WD", "NB", "B", "LB"]
DismissedRole = Literal["striker", "non_striker"]

LEGAL_ONLY_DISMISSALS = {"bowled", "caught", "lbw"}
WIDE_ALLOWED_DISMISSALS = {"stumped", "run_out"}
NO_BALL_ALLOWED_DISMISSALS = {"run_out"}


def format_overs(legal_balls: int) -> str:
    """Format completed overs in standard cricket notation: completed.remaining."""
    if legal_balls < 0:
        raise ValueError("legal_balls cannot be negative.")
    return f"{legal_balls // 6}.{legal_balls % 6}"


def calculate_run_rate(total_runs: int, legal_balls: int) -> float:
    """Calculate current run rate = (total_runs * 6) / legal_balls safely."""
    if legal_balls <= 0:
        return 0.0
    return round((total_runs * 6) / legal_balls, 2)


@dataclass(frozen=True)
class DeliveryOutcome:
    """Immutable description of one cricket delivery before applying to match state."""

    runs_off_bat: int = 0
    extras_type: ExtrasType | None = None
    extras_runs: int = 0
    is_wicket: bool = False
    dismissal_type: str | None = None
    dismissed_role: DismissedRole = "striker"

    @property
    def is_legal(self) -> bool:
        return self.extras_type not in ("WD", "NB")

    @property
    def total_runs_on_ball(self) -> int:
        return self.runs_off_bat + self.extras_runs

    @property
    def running_runs(self) -> int:
        """Runs on which batters cross ends (penalty wide/no-ball run does not rotate)."""
        if self.extras_type == "WD":
            return max(0, self.extras_runs - 1)
        if self.extras_type == "NB":
            return self.runs_off_bat
        if self.extras_type in ("B", "LB"):
            return self.extras_runs
        return self.runs_off_bat


def validate_delivery(outcome: DeliveryOutcome) -> None:
    """Enforce cricket delivery invariants before writing to the database."""
    if outcome.runs_off_bat < 0 or outcome.extras_runs < 0:
        raise ValueError("Runs cannot be negative.")

    if outcome.extras_type is None:
        if outcome.extras_runs != 0:
            raise ValueError("extras_runs must be 0 when extras_type is None.")
    elif outcome.extras_type == "WD":
        if outcome.runs_off_bat != 0:
            raise ValueError("runs_off_bat must be 0 on a wide.")
        if outcome.extras_runs < 1:
            raise ValueError("A wide must include at least 1 extra run.")
    elif outcome.extras_type == "NB":
        if outcome.extras_runs < 1:
            raise ValueError("A no-ball must include at least 1 extra run.")
    elif outcome.extras_type in ("B", "LB"):
        if outcome.runs_off_bat != 0:
            raise ValueError("runs_off_bat must be 0 on a bye or leg-bye.")
        if outcome.extras_runs < 1:
            raise ValueError("A bye or leg-bye must include at least 1 extra run.")
    else:
        raise ValueError(f"Unsupported extras_type: {outcome.extras_type}")

    if outcome.is_wicket:
        if not outcome.dismissal_type:
            raise ValueError("dismissal_type is required when is_wicket is True.")
        dismissal = outcome.dismissal_type.lower()
        if outcome.extras_type == "WD" and dismissal not in WIDE_ALLOWED_DISMISSALS:
            raise ValueError(f"Dismissal '{dismissal}' is not allowed on a wide.")
        if outcome.extras_type == "NB" and dismissal not in NO_BALL_ALLOWED_DISMISSALS:
            raise ValueError(f"Dismissal '{dismissal}' is not allowed on a no-ball.")
        if (
            outcome.extras_type is None
            and dismissal in LEGAL_ONLY_DISMISSALS
            and outcome.runs_off_bat != 0
        ):
            raise ValueError(f"runs_off_bat must be 0 on '{dismissal}'.")
    else:
        if outcome.dismissal_type is not None:
            raise ValueError("dismissal_type must be None when is_wicket is False.")


def _bowling_attack(match: Match) -> list[str]:
    """Use the last 5 players of the bowling XI as the rotating bowling attack."""
    players = match.bowling_players()
    attack = players[-5:] if len(players) >= 5 else players
    return attack or [match.current_bowler]


@dataclass(frozen=True)
class TransitionResult:
    ball: Ball
    over_completed: bool
    innings_ended: bool
    round_rolled: bool


def apply_delivery(
    match: Match,
    outcome: DeliveryOutcome,
    *,
    auto_restart_demo: bool = True,
    demo_match_id: str = "demo",
) -> TransitionResult:
    """Apply a validated delivery to `match`, returning the new `Ball` ORM record.

    Mutates `match` in place so the caller can commit `match` and `ball` atomically
    in a single database transaction.
    """
    validate_delivery(outcome)
    if match.status == "completed":
        raise ValueError(f"Match '{match.id}' is already completed.")

    prev_legal_balls = match.legal_balls
    over_number = (prev_legal_balls // 6) + 1
    is_legal = outcome.is_legal
    new_legal_balls = prev_legal_balls + (1 if is_legal else 0)

    if is_legal:
        ball_in_over = (new_legal_balls % 6) or 6
    else:
        ball_in_over = (prev_legal_balls % 6) + 1

    striker = match.striker
    non_striker = match.non_striker
    bowler = match.current_bowler
    dismissed_batter: str | None = None
    if outcome.is_wicket:
        dismissed_batter = striker if outcome.dismissed_role == "striker" else non_striker

    # Increment global sequence cursor monotonically across all rounds.
    next_seq = match.last_seq + 1
    ball = Ball(
        match_id=match.id,
        seq=next_seq,
        match_round=match.match_round,
        innings=match.innings,
        over_number=over_number,
        ball_in_over=ball_in_over,
        is_legal=is_legal,
        batter=striker,
        bowler=bowler,
        runs_off_bat=outcome.runs_off_bat,
        extras_type=outcome.extras_type,
        extras_runs=outcome.extras_runs,
        total_runs_on_ball=outcome.total_runs_on_ball,
        is_wicket=outcome.is_wicket,
        dismissal_type=outcome.dismissal_type,
        dismissed_batter=dismissed_batter,
    )

    match.last_seq = next_seq
    match.total_runs += outcome.total_runs_on_ball
    match.legal_balls = new_legal_balls
    if outcome.is_wicket:
        match.total_wickets += 1

    # Rotate strike for odd completed running runs.
    if outcome.running_runs % 2 == 1:
        striker, non_striker = non_striker, striker

    # Replace dismissed batter if innings is not all out.
    if outcome.is_wicket and match.total_wickets < 10:
        batting_xi = match.batting_players()
        if match.batting_order_index < len(batting_xi):
            incoming = batting_xi[match.batting_order_index]
            match.batting_order_index += 1
        else:
            incoming = f"Batter {match.batting_order_index + 1}"
            match.batting_order_index += 1

        if dismissed_batter == striker:
            striker = incoming
        else:
            non_striker = incoming

    over_completed = is_legal and (new_legal_balls % 6 == 0)

    target_chased = (
        match.innings == 2
        and match.target_runs is not None
        and match.total_runs >= match.target_runs
    )
    all_out = match.total_wickets >= 10
    overs_finished = new_legal_balls >= match.max_overs * 6
    innings_ended = target_chased or all_out or overs_finished
    round_rolled = False

    if innings_ended:
        if match.innings == 1:
            match.target_runs = match.total_runs + 1
            match.innings = 2
            match.batting_team, match.bowling_team = (
                match.bowling_team,
                match.batting_team,
            )
            match.total_runs = 0
            match.total_wickets = 0
            match.legal_balls = 0
            new_batting_xi = match.batting_players()
            match.striker = new_batting_xi[0]
            match.non_striker = new_batting_xi[1]
            match.batting_order_index = 2
            match.bowler_index = 0
            match.current_bowler = _bowling_attack(match)[0]
        else:
            if auto_restart_demo and match.id == demo_match_id:
                # Roll into a fresh demo round while keeping last_seq strictly increasing.
                match.match_round += 1
                match.innings = 1
                match.batting_team = match.team_a
                match.bowling_team = match.team_b
                match.total_runs = 0
                match.total_wickets = 0
                match.legal_balls = 0
                match.target_runs = None
                fresh_batting_xi = match.batting_players()
                match.striker = fresh_batting_xi[0]
                match.non_striker = fresh_batting_xi[1]
                match.batting_order_index = 2
                match.bowler_index = 0
                match.current_bowler = _bowling_attack(match)[0]
                match.status = "live"
                round_rolled = True
            else:
                match.striker = striker
                match.non_striker = non_striker
                match.status = "completed"
    else:
        if over_completed:
            striker, non_striker = non_striker, striker
            attack = _bowling_attack(match)
            match.bowler_index = (match.bowler_index + 1) % len(attack)
            match.current_bowler = attack[match.bowler_index]
        match.striker = striker
        match.non_striker = non_striker

    return TransitionResult(
        ball=ball,
        over_completed=over_completed,
        innings_ended=innings_ended,
        round_rolled=round_rolled,
    )
