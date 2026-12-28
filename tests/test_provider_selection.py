import pytest

from app.extract.base import ExtractionError
from app.extract.claude import ClaudeExtractor
from app.extract.gemini import GeminiExtractor
from app.extract.openrouter import OpenRouterExtractor
from app.main import MissingKeyExtractor, default_extractor

ENV = (
    "PAYTRAIL_PROVIDER",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENROUTER_API_KEY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)


def test_no_keys_means_pending_mode():
    ex = default_extractor()
    assert isinstance(ex, MissingKeyExtractor)
    with pytest.raises(ExtractionError) as e:
        ex.extract(b"x", "a.png")
    assert e.value.retryable


def test_openrouter_key_alone_selects_openrouter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert isinstance(default_extractor(), OpenRouterExtractor)


def test_gemini_key_alone_selects_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert isinstance(default_extractor(), GeminiExtractor)


def test_priority_is_anthropic_then_gemini_then_openrouter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert isinstance(default_extractor(), GeminiExtractor)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert isinstance(default_extractor(), ClaudeExtractor)


@pytest.mark.parametrize(
    "name,cls", [("openrouter", OpenRouterExtractor), ("gemini", GeminiExtractor), ("claude", ClaudeExtractor)]
)
def test_provider_override_wins_over_priority(monkeypatch, name, cls):
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(k, "k")
    monkeypatch.setenv("PAYTRAIL_PROVIDER", name)
    assert isinstance(default_extractor(), cls)


@pytest.mark.parametrize("name,var", [("openrouter", "OPENROUTER_API_KEY"), ("gemini", "GEMINI_API_KEY")])
def test_forced_provider_without_key_does_not_crash_app(monkeypatch, name, var):
    monkeypatch.setenv("PAYTRAIL_PROVIDER", name)
    ex = default_extractor()
    assert isinstance(ex, MissingKeyExtractor)
    with pytest.raises(ExtractionError) as e:
        ex.extract(b"x", "a.png")
    assert var in str(e.value)
