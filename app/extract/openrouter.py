"""OpenRouter vision extractor (OpenAI-compatible chat completions API).

Works with free models. The default `openrouter/free` router picks a random
free model that supports image input, so quality varies between calls. That
is exactly why every reply is schema-validated and confidence-gated before
it can reach the ledger.
"""
from __future__ import annotations

import base64
import os
from typing import Optional

import httpx

from ..schemas import ExtractedTransaction
from .base import ExtractionError
from .common import PROMPT, media_type, parse_model_reply

URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = os.environ.get("PAYTRAIL_OPENROUTER_MODEL", "openrouter/free")

# Status codes that are worth retrying later (rate limit, upstream outage).
_RETRYABLE = {408, 429, 500, 502, 503, 504}


class OpenRouterExtractor:
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        client: Optional[httpx.Client] = None,
        max_tokens: int = 600,
        timeout: float = 90.0,
    ):
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        if not self.api_key:
            raise ExtractionError("OPENROUTER_API_KEY is not set")
        self.model = model
        self.max_tokens = max_tokens
        self.client = client or httpx.Client(timeout=timeout)

    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        mt = media_type(image_bytes)
        b64 = base64.standard_b64encode(image_bytes).decode()
        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": f"data:{mt};base64,{b64}"}},
                    ],
                }
            ],
        }
        try:
            resp = self.client.post(
                URL, json=payload, headers={"Authorization": f"Bearer {self.api_key}"}
            )
        except httpx.HTTPError as exc:  # timeout, connection error
            raise ExtractionError(f"OpenRouter request failed: {exc}", retryable=True) from exc

        if resp.status_code != 200:
            detail = resp.text[:200].replace("\n", " ")
            raise ExtractionError(
                f"OpenRouter returned HTTP {resp.status_code}: {detail}",
                retryable=resp.status_code in _RETRYABLE,
            )

        try:
            body = resp.json()
        except ValueError as exc:
            raise ExtractionError("OpenRouter returned a non-JSON response", retryable=True) from exc

        # OpenRouter can return HTTP 200 with an error object (upstream failure).
        if isinstance(body, dict) and body.get("error"):
            raise ExtractionError(f"OpenRouter error: {str(body['error'])[:200]}", retryable=True)

        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ExtractionError("OpenRouter response had no message content", retryable=True) from exc
        if isinstance(text, list):  # some providers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        return parse_model_reply(text or "")
