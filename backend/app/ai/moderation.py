from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

logger = logging.getLogger(__name__)

ModerationSource = Literal["local", "gemini", "local_only"]
ModerationFailMode = Literal["strict", "local_only"]


class ModerationUnavailableError(Exception):
    """Raised when the external AI moderation provider cannot produce a verdict."""


@dataclass(frozen=True)
class ModerationDecision:
    allowed: bool
    reason: str
    source: ModerationSource


class ChatModerationProvider(Protocol):
    """Modular chat moderation interface allowing Gemini, mocks, or future providers."""

    async def moderate(self, text: str) -> ModerationDecision: ...


# Deterministic local safety filter patterns targeting clearly abusive, hateful,
# threatening, or sexually explicit content without blocking ordinary cricket talk.
_LOCAL_BLOCK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "violent threat",
        re.compile(
            r"\b("
            r"(i\s*(will|'ll|am going to|gonna)\s*)?(kill|murder|stab|shoot|bomb|blow up)\s+(you|him|her|them|the\s+stadium|everyone)"
            r"|die\s+you\s+\w+"
            r"|hope\s+you\s+die"
            r"|go\s+kill\s+yourself"
            r"|kys"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hate speech or slur",
        re.compile(
            r"\b("
            r"nigger|nigga|faggot|fag|kike|chink|paki|raghead|retard|retarded"
            r"|subhuman|ethnic\s+cleansing|white\s+supremacy|gas\s+the\s+\w+"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "abusive harassment",
        re.compile(
            r"\b("
            r"fuck\s+you|fucking\s+(idiot|loser|moron|bitch|bastard)"
            r"|motherfucker|motherfucking|piece\s+of\s+shit|shut\s+the\s+fuck\s+up"
            r"|you\s+are\s+a\s+(worthless|stupid|pathetic)\s+(idiot|moron|loser|bitch|slut|whore)"
            r"|bitch|slut|whore|cunt|bastard"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sexually explicit content",
        re.compile(
            r"\b("
            r"porn|pornhub|nudes|send\s+nudes|blowjob|handjob|explicit\s+sex"
            r"|rape\s+(you|him|her|them)|molest"
            r")\b",
            re.IGNORECASE,
        ),
    ),
]


def _normalize_for_local_filter(text: str) -> str:
    """Collapse whitespace and simple punctuation obfuscation before pattern matching."""
    lowered = text.lower()
    # Replace common obfuscation characters inside words like f*ck/sh1t lightly
    collapsed = re.sub(r"[_\-\.\*]+", " ", lowered)
    return re.sub(r"\s+", " ", collapsed).strip()


def check_local_safety_filter(text: str) -> ModerationDecision | None:
    """Return a blocking decision if text matches clear abuse/hate/threat/NSFW rules."""
    normalized = _normalize_for_local_filter(text)
    for category, pattern in _LOCAL_BLOCK_PATTERNS:
        if pattern.search(normalized):
            return ModerationDecision(
                allowed=False,
                reason=f"Message rejected by safety filter ({category}).",
                source="local",
            )
    return None


class GeminiChatModerationProvider:
    """Async Gemini REST client for chat safety classification.

    Sends the API key exclusively via the `x-goog-api-key` header (never in URLs or logs).
    """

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

    async def moderate(self, text: str) -> ModerationDecision:
        if not self._api_key:
            raise ModerationUnavailableError("AI moderation provider is not configured.")

        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )
        system_prompt = (
            "You are a strict chat moderator for a live cricket fan room. "
            "Classify whether the user's message is safe to display publicly. "
            "Block hate speech, slurs, harassment, abusive insults, threats of violence, "
            "self-harm encouragement, and sexually explicit content. "
            "Allow normal cricket excitement, banter, and criticism of play. "
            'Respond strictly with JSON: {"allowed": true|false, "reason": "short reason"}.'
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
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
            logger.warning("Gemini moderation request timed out.")
            raise ModerationUnavailableError(
                "Chat moderation timed out. Please try again shortly."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Gemini moderation HTTP transport failure: %s", type(exc).__name__)
            raise ModerationUnavailableError(
                "Chat moderation service is temporarily unavailable."
            ) from exc

        if response.status_code != 200:
            logger.warning("Gemini moderation returned HTTP %d.", response.status_code)
            raise ModerationUnavailableError(
                "Chat moderation service is temporarily unavailable."
            )

        try:
            data = response.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(raw_text)
            allowed = parsed["allowed"]
            if not isinstance(allowed, bool):
                raise ValueError("Missing boolean 'allowed' field.")
            reason = str(parsed.get("reason") or "").strip() or (
                "Approved." if allowed else "Message rejected by moderation."
            )
            return ModerationDecision(allowed=allowed, reason=reason, source="gemini")
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Gemini moderation returned an unexpected payload format.")
            raise ModerationUnavailableError(
                "Chat moderation returned an invalid response."
            ) from exc


async def moderate_chat_message(
    text: str,
    provider: ChatModerationProvider,
    fail_mode: ModerationFailMode = "strict",
) -> ModerationDecision:
    """Run local safety filter first, then AI moderation with safe fail-closed handling."""
    local_verdict = check_local_safety_filter(text)
    if local_verdict is not None:
        return local_verdict

    try:
        return await provider.moderate(text)
    except ModerationUnavailableError:
        if fail_mode == "local_only":
            logger.warning(
                "AI moderation unavailable; approving message via local_only development mode."
            )
            return ModerationDecision(
                allowed=True,
                reason="Approved by local safety filter (development local_only mode).",
                source="local_only",
            )
        # Strict mode (required in production): fail closed.
        raise
