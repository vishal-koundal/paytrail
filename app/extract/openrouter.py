"""OpenRouter vision extractor (OpenAI-compatible chat completions API).

Built for free models, which are shared and flaky: a model can be rate limited
(429) or down (5xx) at any moment. So the extractor takes an ordered list of
models and walks it: a transient failure moves on to the next model, and after
a full pass it waits briefly and tries the list once more. Only credential
problems (401/402/403) stop immediately.

Every reply is still untrusted: it is schema-validated and confidence-gated
downstream, so a weaker fallback model can only send more items to review,
never put wrong data into the ledger silently.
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

URL = "https://openrouter.ai/api/v1/chat/completions"

# Free vision models that do not route through providers flagged as training
# on prompts. Override with PAYTRAIL_OPENROUTER_MODEL (comma-separated, in order).
DEFAULT_MODELS = (
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
)

# HTTP statuses that mean "try again later" rather than "this will never work".
_RETRYABLE = {408, 425, 429, 500, 502, 503, 504}
# Credential or billing problems: another model will not help.
_FATAL = {401, 402, 403}


class _Skip(Exception):
    """This model failed for now; try the next one."""

    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def parse_models(value: Union[str, Sequence[str], None]) -> tuple[str, ...]:
    if value is None:
        value = os.environ.get("PAYTRAIL_OPENROUTER_MODEL", "")
    if isinstance(value, str):
        value = value.split(",")
    models = tuple(m.strip() for m in value if m and m.strip())
    return models or DEFAULT_MODELS


class OpenRouterExtractor:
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
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        if not self.api_key:
            raise ExtractionError("OPENROUTER_API_KEY is not set")
        self.models = parse_models(models)
        self.max_tokens = max_tokens
        self.rounds = max(1, rounds)
        self.backoff = backoff
        self.sleep = sleep
        self.client = client or httpx.Client(timeout=timeout)

    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        mt = media_type(image_bytes)
        data_url = f"data:{mt};base64,{base64.standard_b64encode(image_bytes).decode()}"

        failures: list[str] = []
        any_retryable = False
        for round_no in range(self.rounds):
            if round_no:
                self.sleep(self.backoff * round_no)
            for model in self.models:
                try:
                    return self._try_model(model, data_url)
                except _Skip as skip:
                    failures.append(f"{model}: {skip}")
                    any_retryable = any_retryable or skip.retryable

        raise ExtractionError(
            "OpenRouter failed on every model (" + "; ".join(failures[-len(self.models):]) + ")",
            retryable=any_retryable,
        )

    def _try_model(self, model: str, data_url: str) -> ExtractedTransaction:
        payload = {
            "model": model,
            "max_tokens": self.max_tokens,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        try:
            resp = self.client.post(
                URL, json=payload, headers={"Authorization": f"Bearer {self.api_key}"}
            )
        except httpx.HTTPError as exc:  # timeout, connection error
            raise _Skip(f"request failed: {exc}", retryable=True) from exc

        if resp.status_code in _FATAL:
            raise ExtractionError(
                f"OpenRouter rejected the request (HTTP {resp.status_code}): "
                f"{resp.text[:200]}".replace("\n", " "),
                retryable=False,
            )
        if resp.status_code != 200:
            detail = resp.text[:160].replace("\n", " ")
            raise _Skip(
                f"HTTP {resp.status_code} {detail}",
                retryable=resp.status_code in _RETRYABLE,
            )

        try:
            body = resp.json()
        except ValueError as exc:
            raise _Skip("non-JSON response", retryable=True) from exc

        # OpenRouter can return HTTP 200 with an error object (upstream failure).
        if isinstance(body, dict) and body.get("error"):
            raise _Skip(f"error body {str(body['error'])[:160]}", retryable=True)

        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise _Skip("response had no message content", retryable=True) from exc
        if isinstance(text, list):  # some providers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))

        try:
            return parse_model_reply(text or "")
        except ExtractionError as exc:
            # The model answered but not in the required format; another model may do better.
            raise _Skip(str(exc), retryable=False) from exc
