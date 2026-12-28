import json

import httpx
import pytest

from app.extract.base import ExtractionError
from app.extract.gemini import DEFAULT_MODELS, GeminiExtractor, parse_models

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16

GOOD = """{
  "amount": {"value": "250.50", "confidence": 0.95},
  "occurred_at": {"value": "2026-12-16T09:30:00", "confidence": 0.9},
  "merchant": {"value": "Swiggy", "confidence": 0.9},
  "status": {"value": "success", "confidence": 0.99},
  "app": {"value": "gpay", "confidence": 0.9},
  "reference_id": {"value": "UPI123", "confidence": 0.8}
}"""


def extractor(handler, models="m1,m2", rounds=2):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    sleeps = []
    ex = GeminiExtractor(
        api_key="test-key", models=models, client=client, rounds=rounds, sleep=sleeps.append
    )
    ex.sleeps = sleeps
    return ex


def ok(text):
    return httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]}
    )


def model_in(request):
    return request.url.path.split("/models/")[1].split(":")[0]


def test_success_and_request_shape():
    seen = {}

    def handler(request):
        seen["key"] = request.headers["x-goog-api-key"]
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.read())
        return ok(GOOD)

    tx = extractor(handler).extract(PNG, "a.png")
    assert tx.merchant.value == "Swiggy"
    assert seen["key"] == "test-key"
    assert seen["url"].endswith("/models/m1:generateContent")
    parts = seen["body"]["contents"][0]["parts"]
    assert parts[0]["inline_data"]["mime_type"] == "image/png"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert "key=" not in seen["url"]  # the key travels in a header, never in the URL


def test_defaults_and_parsing(monkeypatch):
    assert parse_models(None) == DEFAULT_MODELS
    assert parse_models(" a , b ,, c ") == ("a", "b", "c")
    monkeypatch.setenv("PAYTRAIL_GEMINI_MODEL", "gemini-x")
    assert parse_models(None) == ("gemini-x",)


def test_rate_limit_falls_through_to_next_model():
    calls = []

    def handler(request):
        calls.append(model_in(request))
        if model_in(request) == "m1":
            return httpx.Response(429, text="quota exceeded")
        return ok(GOOD)

    assert extractor(handler).extract(PNG, "a.png").amount.value is not None
    assert calls == ["m1", "m2"]


def test_waits_and_retries_after_full_failed_pass():
    state = {"n": 0}

    def handler(request):
        state["n"] += 1
        return httpx.Response(503, text="overloaded") if state["n"] <= 2 else ok(GOOD)

    ex = extractor(handler)
    assert ex.extract(PNG, "a.png").merchant.value == "Swiggy"
    assert len(ex.sleeps) == 1


def test_all_models_exhausted_is_retryable():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: httpx.Response(429, text="quota")).extract(PNG, "a.png")
    assert e.value.retryable and "Gemini failed on every model" in str(e.value)


def test_invalid_key_is_http_400_and_fatal():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text='{"error": {"message": "API key not valid. Please pass a valid API key."}}')

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert not e.value.retryable and len(calls) == 1


def test_forbidden_is_fatal():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: httpx.Response(403, text="permission denied")).extract(PNG, "a.png")
    assert not e.value.retryable


def test_blocked_prompt_without_candidates_moves_on():
    def handler(request):
        if model_in(request) == "m1":
            return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
        return ok(GOOD)

    assert extractor(handler).extract(PNG, "a.png").merchant.value == "Swiggy"


def test_chatty_reply_is_not_trusted():
    ex = extractor(lambda r: ok("This looks like a payment of 250 rupees."))
    with pytest.raises(ExtractionError) as e:
        ex.extract(PNG, "a.png")
    assert not e.value.retryable


def test_network_error_is_retryable():
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert e.value.retryable


def test_missing_key_fails_fast(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ExtractionError):
        GeminiExtractor()


def test_google_api_key_is_accepted_as_fallback_name(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "g-key")
    assert GeminiExtractor().api_key == "g-key"
