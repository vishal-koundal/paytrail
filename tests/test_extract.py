from types import SimpleNamespace

import pytest

from app.extract.base import ExtractionError
from app.extract.claude import ClaudeExtractor, parse_model_reply

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16

GOOD = """{
  "amount": {"value": "250.50", "confidence": 0.95},
  "occurred_at": {"value": "2026-12-16T09:30:00", "confidence": 0.9},
  "merchant": {"value": "Swiggy", "confidence": 0.9},
  "status": {"value": "success", "confidence": 0.99},
  "app": {"value": "gpay", "confidence": 0.9},
  "reference_id": {"value": "UPI123", "confidence": 0.8}
}"""


class FakeClient:
    def __init__(self, text=None, exc=None):
        self.text, self.exc = text, exc
        self.messages = self

    def create(self, **kwargs):
        if self.exc:
            raise self.exc
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)])


def test_parses_clean_json():
    tx = parse_model_reply(GOOD)
    assert str(tx.amount.value) == "250.50" and tx.merchant.value == "Swiggy"


def test_strips_code_fences():
    tx = parse_model_reply("```json\n" + GOOD + "\n```")
    assert tx.reference_id.value == "UPI123"


def test_invalid_json_is_rejected():
    with pytest.raises(ExtractionError) as e:
        parse_model_reply("Sorry, I cannot read this image.")
    assert not e.value.retryable


def test_wrong_schema_is_rejected():
    with pytest.raises(ExtractionError):
        parse_model_reply('{"amount": {"value": "abc", "confidence": 5}}')


def test_null_fields_allowed_for_unreadable_values():
    tx = parse_model_reply('{"amount": {"value": null, "confidence": 0.0}}')
    assert tx.amount.value is None


def test_api_failure_is_retryable():
    ex = ClaudeExtractor(client=FakeClient(exc=RuntimeError("503")))
    with pytest.raises(ExtractionError) as e:
        ex.extract(PNG, "a.png")
    assert e.value.retryable


def test_end_to_end_with_fake_client():
    ex = ClaudeExtractor(client=FakeClient(text=GOOD))
    assert ex.extract(PNG, "a.png").amount.value is not None


def test_unsupported_image_format():
    ex = ClaudeExtractor(client=FakeClient(text=GOOD))
    with pytest.raises(ExtractionError):
        ex.extract(b"GIF89a....", "a.gif")
