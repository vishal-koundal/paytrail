"""Claude vision extractor (Anthropic API).

The model's reply is untrusted: it is parsed and schema-validated in
`common.parse_model_reply`, and any deviation raises ExtractionError.
"""
from __future__ import annotations

import base64
import os

from ..schemas import ExtractedTransaction
from .base import ExtractionError
from .common import PROMPT, media_type, parse_model_reply

DEFAULT_MODEL = os.environ.get("PAYTRAIL_MODEL", "claude-sonnet-5-5")

__all__ = ["ClaudeExtractor", "parse_model_reply"]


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
        mt = media_type(image_bytes)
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
                                "source": {"type": "base64", "media_type": mt, "data": b64},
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
