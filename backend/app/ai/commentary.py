from __future__ import annotations

import json
import logging
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)


class CommentaryUnavailableError(Exception):
    """Raised when the AI commentary provider cannot produce a grounded line."""


class CommentaryProvider(Protocol):
    """Modular commentary provider interface (Gemini, mock, or future provider)."""

    async def generate_commentary(self, facts: dict[str, Any]) -> str: ...


def build_fallback_commentary(facts: dict[str, Any]) -> str:
    """Build a strictly factual fallback commentary line when AI is unavailable.

    Never fabricates shot types, fielders, speeds, or unverified match context.
    """
    over_label = facts["over_label"]
    batter = facts["batter"]
    bowler = facts["bowler"]
    runs_off_bat = int(facts["runs_off_bat"])
    extras_type = facts["extras_type"]
    extras_runs = int(facts["extras_runs"])
    total_runs_on_ball = int(facts["total_runs_on_ball"])
    is_wicket = bool(facts["is_wicket"])
    dismissal_type = facts["dismissal_type"]
    dismissed_batter = facts["dismissed_batter"] or batter
    batting_team = facts["batting_team"]
    score_runs = int(facts["score_runs"])
    score_wickets = int(facts["score_wickets"])

    if is_wicket:
        how = dismissal_type.replace("_", " ") if dismissal_type else "out"
        prefix = f"{over_label} (W): Wicket! {dismissed_batter} dismissed ({how}) off {bowler}."
        if total_runs_on_ball > 0:
            prefix += f" {total_runs_on_ball} run(s) added."
    elif extras_type == "WD":
        prefix = f"{over_label} (WD): Wide bowled by {bowler} to {batter} ({extras_runs} extra run(s))."
    elif extras_type == "NB":
        if runs_off_bat > 0:
            prefix = (
                f"{over_label} (NB+{runs_off_bat}): No-ball by {bowler}; "
                f"{batter} scores {runs_off_bat} ({total_runs_on_ball} total runs)."
            )
        else:
            prefix = (
                f"{over_label} (NB): No-ball by {bowler} to {batter} "
                f"({extras_runs} extra run(s))."
            )
    elif extras_type == "B":
        prefix = f"{over_label} (B): {extras_runs} bye(s) off {bowler} to {batter}."
    elif extras_type == "LB":
        prefix = f"{over_label} (LB): {extras_runs} leg-bye(s) off {bowler} to {batter}."
    elif runs_off_bat == 0:
        prefix = f"{over_label}: Dot ball from {bowler} to {batter}."
    elif runs_off_bat == 4:
        prefix = f"{over_label}: FOUR! {batter} scores 4 off {bowler}."
    elif runs_off_bat == 6:
        prefix = f"{over_label}: SIX! {batter} hits 6 off {bowler}."
    else:
        run_word = "run" if runs_off_bat == 1 else "runs"
        prefix = f"{over_label}: {batter} takes {runs_off_bat} {run_word} off {bowler}."

    return f"{prefix} {batting_team} {score_runs}/{score_wickets}."


class GeminiCommentaryProvider:
    """Async Gemini REST client generating one grounded commentary line from ball facts."""

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "gemini-2.0-flash",
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    async def generate_commentary(self, facts: dict[str, Any]) -> str:
        if not self._api_key:
            raise CommentaryUnavailableError("AI commentary provider is not configured.")

        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )
        system_prompt = (
            "You are a concise cricket commentator. Write ONE short, engaging commentary "
            "sentence (max 28 words) describing the single delivery in the provided JSON facts. "
            "Use ONLY facts present in the JSON. Never invent shot types, fielding positions, "
            "ball speeds, weather, player histories, scores, or statistics."
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": json.dumps(facts, ensure_ascii=True)}],
                }
            ],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 80},
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            logger.warning("Gemini commentary request timed out.")
            raise CommentaryUnavailableError("AI commentary timed out.") from exc
        except httpx.HTTPError as exc:
            logger.warning("Gemini commentary HTTP failure: %s", type(exc).__name__)
            raise CommentaryUnavailableError("AI commentary service unavailable.") from exc

        if response.status_code != 200:
            logger.warning("Gemini commentary returned HTTP %d.", response.status_code)
            raise CommentaryUnavailableError("AI commentary service unavailable.")

        try:
            data = response.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            if not isinstance(raw_text, str):
                raise ValueError("Commentary text must be a string.")
            cleaned = " ".join(raw_text.strip().split())
            if not cleaned:
                raise ValueError("Commentary text was empty.")
            return cleaned[:400]
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Gemini commentary returned an invalid payload.")
            raise CommentaryUnavailableError("AI commentary returned an invalid response.") from exc
