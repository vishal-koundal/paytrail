"""Claude vision extractor.

The model is asked for strict JSON. Its reply is treated as untrusted: it is
parsed and schema-validated, and any deviation raises ExtractionError.
"""
from __future__ import annotations

import base64
import json
import os
import re

from pydantic import ValidationError

from ..schemas import ExtractedTransaction
from .base import ExtractionError

DEFAULT_MODEL = os.environ.get("PAYTRAIL_MODEL", "claude-sonnet-5-5")

PROMPT = """You are reading a screenshot of a UPI payment confirmation or a payment-history entry
from an Indian payments app (Google Pay, PhonePe, Paytm or similar).

Extract these fields and return ONLY a JSON object, with no prose and no code fences:

{
  "amount":       {"value": "<number as string, no currency symbol>", "confidence": <0..1>},
  "occurred_at":  {"value": "<ISO 8601 datetime, e.g. 2026-12-16T09:30:00>", "confidence": <0..1>},
  "merchant":     {"value": "<payee name as shown>", "confidence": <0..1>},
  "status":       {"value": "success" | "failed" | "pending", "confidence": <0..1>},
  "app":          {"value": "gpay" | "phonepe" | "paytm" | "other", "confidence": <0..1>},
  "reference_id": {"value": "<UPI transaction / reference id>", "confidence": <0..1>}
}

Rules:
- Use null for a value you cannot read. Never guess.
- Confidence reflects how clearly the field is visible: 0.9+ only if sharp and unambiguous,
  below 0.5 if blurry, cropped, or inferred.
- The amount is what was paid, not a balance, cashback or fee.
"""

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _media_type(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\x89PNG"):
        return "image/png"
    if image_bytes.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    raise ExtractionError("unsupported image format (use PNG, JPEG or WebP)")


def parse_model_reply(text: str) -> ExtractedTransaction:
    """Parse untrusted model text into a schema-checked transaction."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ExtractionError(f"model did not return valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ExtractionError("model JSON was not an object")
    try:
        return ExtractedTransaction.model_validate(data)
    except ValidationError as exc:
        raise ExtractionError(f"model JSON failed schema validation: {exc}") from exc


class ClaudeExtractor:
    def __init__(self, client=None, model: str = DEFAULT_MODEL, max_tokens: int = 600):
        if client is None:
            import anthropic

            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise ExtractionError("ANTHROPIC_API_KEY is not set")
            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.max_tokens = max_tokens

    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        media_type = _media_type(image_bytes)
        b64 = base64.standard_b64encode(image_bytes).decode()
        try:
            msg = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": b64,
                                },
                            },
                            {"type": "text", "text": PROMPT},
                        ],
                    }
                ],
            )
        except Exception as exc:  # network, rate limit, 5xx: transient
            raise ExtractionError(f"extraction API call failed: {exc}", retryable=True) from exc

        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return parse_model_reply(text)
