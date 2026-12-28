"""Google Gemini vision extractor (Gemini API, generateContent REST endpoint).

Uses a free-tier-friendly model list with the same fallback behaviour as the
OpenRouter extractor. Replies are untrusted: schema-validated and
confidence-gated downstream.

Privacy: Google's free tier may use submitted content to improve its products.
Redact payment screenshots before using the free tier with real data.
"""
from __future__ import annotations

import base64
import os
import time
from typing import Callable, Optional, Sequence, Union

import httpx

from ..schemas import ExtractedTransaction
from .base import ExtractionError
from .common import PROMPT, media_type, parse_model_reply
from .fallback import Skip, run_with_fallback

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Model ids as listed on Google's pricing page with a free tier and image input.
DEFAULT_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
)

_RETRYABLE = {408, 425, 429, 500, 502, 503, 504}
_FATAL = {401, 403}


def parse_models(value: Union[str, Sequence[str], None]) -> tuple[str, ...]:
    if value is None:
        value = os.environ.get("PAYTRAIL_GEMINI_MODEL", "")
    if isinstance(value, str):
        value = value.split(",")
    models = tuple(m.strip() for m in value if m and m.strip())
    return models or DEFAULT_MODELS


def api_key_from_env() -> Optional[str]:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


class GeminiExtractor:
    def __init__(
        self,
        api_key: Optional[str] = None,
        models: Union[str, Sequence[str], None] = None,
        client: Optional[httpx.Client] = None,
        max_tokens: int = 600,
        timeout: float = 60.0,
        rounds: int = 2,
        backoff: float = 3.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.api_key = api_key or api_key_from_env()
        if not self.api_key:
            raise ExtractionError("GEMINI_API_KEY is not set")
        self.models = parse_models(models)
        self.max_tokens = max_tokens
        self.rounds = max(1, rounds)
        self.backoff = backoff
        self.sleep = sleep
        self.client = client or httpx.Client(timeout=timeout)

    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        mt = media_type(image_bytes)
        b64 = base64.standard_b64encode(image_bytes).decode()
        return run_with_fallback(
            self.models,
            lambda model: self._try_model(model, mt, b64),
            provider="Gemini",
            rounds=self.rounds,
            backoff=self.backoff,
            sleep=self.sleep,
        )

    def _try_model(self, model: str, mt: str, b64: str) -> ExtractedTransaction:
        payload = {
            "contents": [
                {
                    "parts": [
                        {"inline_data": {"mime_type": mt, "data": b64}},
                        {"text": PROMPT},
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": self.max_tokens,
                "responseMimeType": "application/json",
            },
        }
        try:
            resp = self.client.post(
                f"{BASE_URL}/{model}:generateContent",
                json=payload,
                headers={"x-goog-api-key": self.api_key},
            )
        except httpx.HTTPError as exc:  # timeout, connection error
            raise Skip(f"request failed: {exc}", retryable=True) from exc

        text = resp.text[:200].replace("\n", " ")
        # Gemini reports an invalid key as HTTP 400, not 401.
        bad_key = resp.status_code == 400 and "API key not valid" in resp.text
        if resp.status_code in _FATAL or bad_key:
            raise ExtractionError(
                f"Gemini rejected the API key or permissions (HTTP {resp.status_code}): {text}",
                retryable=False,
            )
        if resp.status_code != 200:
            raise Skip(
                f"HTTP {resp.status_code} {text}",
                retryable=resp.status_code in _RETRYABLE,
            )

        try:
            body = resp.json()
        except ValueError as exc:
            raise Skip("non-JSON response", retryable=True) from exc

        try:
            parts = body["candidates"][0]["content"]["parts"]
            reply = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except (KeyError, IndexError, TypeError) as exc:
            # No candidates usually means the prompt or image was blocked.
            reason = ""
            if isinstance(body, dict):
                reason = str((body.get("promptFeedback") or {}).get("blockReason", ""))
            raise Skip(f"no reply from model {reason}".strip(), retryable=False) from exc

        try:
            return parse_model_reply(reply)
        except ExtractionError as exc:
            raise Skip(str(exc), retryable=False) from exc
