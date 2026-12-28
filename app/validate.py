"""Validation stage: decides whether extracted data may enter the ledger.

The LLM output is untrusted. This stage applies hard sanity rules (errors)
and per-field confidence checks (low_confidence).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .schemas import (
    CONFIDENCE_THRESHOLD,
    ExtractedTransaction,
    PaymentStatus,
    ValidationResult,
)

# Largest single UPI payment we treat as plausible (NPCI per-transaction cap).
MAX_PLAUSIBLE_AMOUNT = Decimal("1000000")
# Fields that must be present and trustworthy to auto-accept an entry.
CRITICAL_FIELDS = ("amount", "occurred_at", "merchant", "status")
# UPI apps show Indian wall-clock time, so "now" must be IST as well.
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    """Current Indian wall-clock time, naive like the extracted dates."""
    return datetime.now(IST).replace(tzinfo=None)


def validate(
    tx: ExtractedTransaction,
    now: datetime | None = None,
    threshold: float = CONFIDENCE_THRESHOLD,
) -> ValidationResult:
    now = now or now_ist()
    errors: list[str] = []
    low: list[str] = []

    for name in CRITICAL_FIELDS:
        field = getattr(tx, name)
        if field.value is None:
            errors.append(f"missing {name}")
        elif field.confidence < threshold:
            low.append(name)

    amount = tx.amount.value
    if amount is not None:
        if amount <= 0:
            errors.append("amount must be positive")
        elif amount > MAX_PLAUSIBLE_AMOUNT:
            errors.append("amount is implausibly large")

    when = tx.occurred_at.value
    if when is not None:
        when = when.replace(tzinfo=None)
        if when > now + timedelta(minutes=5):
            errors.append("date is in the future")

    merchant = tx.merchant.value
    if merchant is not None and not merchant.strip():
        errors.append("missing merchant")

    # Only a successful payment moved money. Flag anything else rather than
    # silently counting it as spending.
    if tx.status.value == PaymentStatus.FAILED:
        errors.append("payment failed; not counted as spending")
    elif tx.status.value == PaymentStatus.PENDING:
        errors.append("payment pending; not counted as spending")

    return ValidationResult(ok=not (errors or low), errors=errors, low_confidence=low)
