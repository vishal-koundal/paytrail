from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.schemas import ExtractedTransaction, PaymentStatus, Scored
from app.validate import validate

NOW = datetime(2026, 12, 17, 12, 0)


def make(**over):
    base = dict(
        amount=Scored[Decimal](value=Decimal("250.00"), confidence=0.95),
        occurred_at=Scored[datetime](value=datetime(2026, 12, 16, 9, 30), confidence=0.9),
        merchant=Scored[str](value="Swiggy", confidence=0.92),
        status=Scored[PaymentStatus](value=PaymentStatus.SUCCESS, confidence=0.99),
        app=Scored[str](value="gpay", confidence=0.9),
        reference_id=Scored[str](value="UPI123", confidence=0.8),
    )
    base.update(over)
    return ExtractedTransaction(**base)


def test_clean_transaction_is_ok():
    r = validate(make(), now=NOW)
    assert r.ok and not r.needs_review


def test_low_confidence_amount_goes_to_review():
    r = validate(make(amount=Scored[Decimal](value=Decimal("250"), confidence=0.4)), now=NOW)
    assert not r.ok and r.low_confidence == ["amount"] and r.needs_review


def test_missing_amount_is_error():
    r = validate(make(amount=Scored[Decimal]()), now=NOW)
    assert "missing amount" in r.errors


def test_non_positive_amount_rejected():
    r = validate(make(amount=Scored[Decimal](value=Decimal("0"), confidence=0.99)), now=NOW)
    assert "amount must be positive" in r.errors


def test_future_date_rejected():
    r = validate(
        make(occurred_at=Scored[datetime](value=datetime(2027, 1, 1), confidence=0.99)),
        now=NOW,
    )
    assert "date is in the future" in r.errors


def test_failed_payment_is_not_spending():
    r = validate(
        make(status=Scored[PaymentStatus](value=PaymentStatus.FAILED, confidence=0.99)),
        now=NOW,
    )
    assert any("failed" in e for e in r.errors)


def test_implausible_amount_rejected():
    r = validate(make(amount=Scored[Decimal](value=Decimal("99999999"), confidence=0.99)), now=NOW)
    assert "amount is implausibly large" in r.errors


def test_payment_made_just_now_in_india_is_not_in_the_future():
    ist_now = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).replace(tzinfo=None)
    just_now = Scored[datetime](value=ist_now - timedelta(minutes=1), confidence=0.99)
    assert validate(make(occurred_at=just_now)).ok

    later = Scored[datetime](value=ist_now + timedelta(hours=1), confidence=0.99)
    assert "date is in the future" in validate(make(occurred_at=later)).errors


def test_pending_payment_is_not_spending():
    r = validate(
        make(status=Scored[PaymentStatus](value=PaymentStatus.PENDING, confidence=0.99)),
        now=NOW,
    )
    assert any("pending" in e for e in r.errors)
