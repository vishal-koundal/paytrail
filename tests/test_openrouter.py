import json

import httpx
import pytest

from app.extract.base import ExtractionError
from app.extract.openrouter import DEFAULT_MODELS, OpenRouterExtractor, parse_models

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
    ex = OpenRouterExtractor(
        api_key="test-key", models=models, client=client, rounds=rounds, sleep=sleeps.append
    )
    ex.sleeps = sleeps
    return ex


def ok(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def model_of(request):
    return json.loads(request.read())["model"]


def test_success_and_request_shape():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read().decode()
        return ok(GOOD)

    tx = extractor(handler).extract(PNG, "a.png")
    assert tx.merchant.value == "Swiggy"
    assert seen["auth"] == "Bearer test-key"
    assert "data:image/png;base64," in seen["body"] and '"m1"' in seen["body"]


def test_defaults_avoid_router_and_nvidia():
    assert all(m.startswith("google/") for m in DEFAULT_MODELS)
    assert parse_models(None) == DEFAULT_MODELS


def test_model_list_parsing(monkeypatch):
    assert parse_models(" a , b ,, c ") == ("a", "b", "c")
    monkeypatch.setenv("PAYTRAIL_OPENROUTER_MODEL", "x/y:free")
    assert parse_models(None) == ("x/y:free",)


def test_rate_limited_model_falls_through_to_next():
    calls = []

    def handler(request):
        calls.append(model_of(request))
        if model_of(request) == "m1":
            return httpx.Response(429, text="rate limited upstream")
        return ok(GOOD)

    ex = extractor(handler)
    assert ex.extract(PNG, "a.png").amount.value is not None
    assert calls == ["m1", "m2"]
    assert ex.sleeps == []  # no waiting when the next model works


def test_waits_and_retries_the_list_after_a_full_failed_pass():
    state = {"n": 0}

    def handler(request):
        state["n"] += 1
        return httpx.Response(503, text="down") if state["n"] <= 2 else ok(GOOD)

    ex = extractor(handler)
    assert ex.extract(PNG, "a.png").merchant.value == "Swiggy"
    assert state["n"] == 3 and len(ex.sleeps) == 1


def test_all_models_transient_failure_is_retryable():
    ex = extractor(lambda r: httpx.Response(429, text="slow down"))
    with pytest.raises(ExtractionError) as e:
        ex.extract(PNG, "a.png")
    assert e.value.retryable and "every model" in str(e.value)


def test_bad_key_stops_immediately_and_is_not_retryable():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, text="invalid key")

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert not e.value.retryable and "401" in str(e.value)
    assert len(calls) == 1  # did not burn requests on other models


def test_out_of_credits_is_fatal():
    with pytest.raises(ExtractionError) as e:
        extractor(lambda r: httpx.Response(402, text="no credits")).extract(PNG, "a.png")
    assert not e.value.retryable


def test_unknown_model_404_falls_through():
    def handler(request):
        if model_of(request) == "m1":
            return httpx.Response(404, text="no endpoints found")
        return ok(GOOD)

    assert extractor(handler).extract(PNG, "a.png").merchant.value == "Swiggy"


def test_chatty_reply_moves_to_next_model():
    def handler(request):
        if model_of(request) == "m1":
            return ok("I can see a payment of 250 rupees.")
        return ok(GOOD)

    assert extractor(handler).extract(PNG, "a.png").amount.value is not None


def test_every_model_unparseable_is_failed_not_pending():
    ex = extractor(lambda r: ok("no json here"))
    with pytest.raises(ExtractionError) as e:
        ex.extract(PNG, "a.png")
    assert not e.value.retryable


def test_fenced_reply_is_parsed():
    tx = extractor(lambda r: ok("```json\n" + GOOD + "\n```")).extract(PNG, "a.png")
    assert tx.reference_id.value == "UPI123"


def test_http_200_with_error_body_falls_through():
    def handler(request):
        if model_of(request) == "m1":
            return httpx.Response(200, json={"error": {"message": "upstream down"}})
        return ok(GOOD)

    assert extractor(handler).extract(PNG, "a.png").merchant.value == "Swiggy"


def test_empty_choices_and_null_content_are_handled():
    with pytest.raises(ExtractionError):
        extractor(lambda r: httpx.Response(200, json={"choices": []})).extract(PNG, "a.png")
    with pytest.raises(ExtractionError):
        extractor(lambda r: ok(None)).extract(PNG, "a.png")


def test_network_error_is_retryable():
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(ExtractionError) as e:
        extractor(handler).extract(PNG, "a.png")
    assert e.value.retryable


def test_unsupported_image_fails_before_any_request():
    calls = []
    ex = extractor(lambda r: calls.append(1) or ok(GOOD))
    with pytest.raises(ExtractionError):
        ex.extract(b"GIF89a....", "a.gif")
    assert calls == []


def test_missing_key_fails_fast(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ExtractionError):
        OpenRouterExtractor()
