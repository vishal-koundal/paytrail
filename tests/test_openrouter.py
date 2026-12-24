import httpx
import pytest

from app.extract.base import ExtractionError
from app.extract.openrouter import OpenRouterExtractor

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16

GOOD = """{
  "amount": {"value": "250.50", "confidence": 0.95},
  "occurred_at": {"value": "2026-12-16T09:30:00", "confidence": 0.9},
  "merchant": {"value": "Swiggy", "confidence": 0.9},
  "status": {"value": "success", "confidence": 0.99},
  "app": {"value": "gpay", "confidence": 0.9},
  "reference_id": {"value": "UPI123", "confidence": 0.8}
}"""


def extractor(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenRouterExtractor(api_key="test-key", client=client)


def ok(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_success_and_request_shape():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read().decode()
        return ok(GOOD)

    tx = extractor(handler).extract(PNG, "a.png")
    assert tx.merchant.value == "Swiggy"
    assert seen["auth"] == "Bearer test-key"
    assert "data:image/png;base64," in seen["body"] and "openrouter/free" in seen["body"]


def test_fenced_reply_is_parsed():
    tx = extractor(lambda r: ok("```json\n" + GOOD + "\n```")).extract(PNG, "a.png")
    assert tx.reference_id.value == "UPI123"


def test_rate_limit_is_retryable():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: httpx.Response(429, text="rate limited")).extract(PNG, "a.png")
    assert e.value.retryable


def test_bad_key_is_not_retryable():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: httpx.Response(401, text="invalid key")).extract(PNG, "a.png")
    assert not e.value.retryable and "401" in str(e.value)


def test_http_200_with_error_body_is_retryable():
    def handler(r):
        return httpx.Response(200, json={"error": {"message": "upstream down"}})

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert e.value.retryable


def test_empty_or_missing_content_is_handled():
    with pytest.raises(ExtractionError):
        extractor(lambda r: httpx.Response(200, json={"choices": []})).extract(PNG, "a.png")
    with pytest.raises(ExtractionError):
        extractor(lambda r: ok(None)).extract(PNG, "a.png")


def test_chatty_model_reply_is_rejected_not_trusted():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: ok("I can see a payment of 250 rupees.")).extract(PNG, "a.png")
    assert not e.value.retryable


def test_network_error_is_retryable():
    def handler(r):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert e.value.retryable


def test_missing_key_fails_fast(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ExtractionError):
        OpenRouterExtractor()
