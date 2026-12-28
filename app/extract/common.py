"""Pieces shared by every vision extractor: the prompt and the untrusted-reply parser."""
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from ..schemas import CATEGORIES, UNCATEGORIZED, ExtractedTransaction
from .base import ExtractionError

PROMPT = """You are reading a screenshot of a UPI payment confirmation or a payment-history entry
from an Indian payments app (Google Pay, PhonePe, Paytm or similar).

Extract these fields and return ONLY a JSON object, with no prose and no code fences:

{
  "amount":       {"value": "<number as string, no currency symbol>", "confidence": <0..1>},
  "occurred_at":  {"value": "<ISO 8601 datetime, e.g. 2026-12-16T09:30:00>", "confidence": <0..1>},
  "merchant":     {"value": "<payee name as shown>", "confidence": <0..1>},
  "status":       {"value": "success" | "failed" | "pending", "confidence": <0..1>},
  "app":          {"value": "<app the screenshot was taken in>", "confidence": <0..1>},
  "reference_id": {"value": "<UPI transaction / reference id>", "confidence": <0..1>},
  "category":     {"value": <CATEGORIES>, "confidence": <0..1>}
}

Rules:
- Use null for a value you cannot read. Never guess.
- Confidence reflects how clearly the field is visible: 0.9+ only if sharp and unambiguous,
  below 0.5 if blurry, cropped, or inferred.
- The amount is what was paid, not a balance, cashback or fee.
- app is the app whose screen this is, judged by its logo, name or layout. Use "gpay", "phonepe" or "paytm" for
  those three. For any other app, such as a bank's own app, use its name as shown (for example "HDFC Bank").
  A bank named only as the account that paid or received the money is not the app. A UPI logo does not
  identify the app either. If nothing identifies the app, use null; do not assume Google Pay.
- category is the kind of spending, judged from the merchant name and any note shown. Use null when they do not
  tell you, for example when the payee is a person. It is always inferred, so here confidence means how sure you
  are of the category: 0.9 for a well-known brand or a clear word like "restaurant", below 0.5 for a guess.
- If the image is not a payment screenshot, return null for every value with confidence 0.
""".replace("<CATEGORIES>", " | ".join(f'"{c}"' for c in CATEGORIES if c != UNCATEGORIZED))

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def media_type(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\x89PNG"):
        return "image/png"
    if image_bytes.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    raise ExtractionError("unsupported image format (use PNG, JPEG or WebP)")


def parse_model_reply(text: str) -> ExtractedTransaction:
    """Parse untrusted model text into a schema-checked transaction."""
    cleaned = _FENCE.sub("", (text or "").strip())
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
