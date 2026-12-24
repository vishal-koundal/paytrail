import pytest

from app.extract.base import ExtractionError
from app.extract.claude import ClaudeExtractor
from app.extract.openrouter import OpenRouterExtractor
from app.main import MissingKeyExtractor, default_extractor

ENV = ("PAYTRAIL_PROVIDER", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")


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


def test_anthropic_key_wins_when_both_present(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert isinstance(default_extractor(), ClaudeExtractor)


def test_provider_override_forces_openrouter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("PAYTRAIL_PROVIDER", "openrouter")
    assert isinstance(default_extractor(), OpenRouterExtractor)


def test_forced_provider_without_key_does_not_crash_app(monkeypatch):
    monkeypatch.setenv("PAYTRAIL_PROVIDER", "openrouter")
    ex = default_extractor()
    assert isinstance(ex, MissingKeyExtractor)
    with pytest.raises(ExtractionError) as e:
        ex.extract(b"x", "a.png")
    assert "OPENROUTER_API_KEY" in str(e.value)
