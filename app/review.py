"""Review queue: resolve uncertain items with a human correction.

A correction is trusted (confidence 1.0) but still passes through validation,
so a user cannot push an impossible entry into the ledger. A category chosen
by the user is turned into a learned rule for future uploads.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from .categorize import CATEGORIES, learn_rule
from .db import ReviewItem, Transaction, Upload
from .pipeline import Outcome, store_validated
from .schemas import ExtractedTransaction, PaymentStatus, Scored
from .validate import validate


class Correction(BaseModel):
    amount: Optional[str] = None
    occurred_at: Optional[datetime] = None
    merchant: Optional[str] = None
    status: Optional[PaymentStatus] = None
    app: Optional[str] = None
    category: Optional[str] = None


class ReviewError(Exception):
    pass


def apply_correction(session: Session, item: ReviewItem, fix: Correction) -> Outcome:
    if item.resolved:
        raise ReviewError("review item is already resolved")
    if fix.category is not None and fix.category not in CATEGORIES:
        raise ReviewError(f"unknown category: {fix.category}")

    tx = ExtractedTransaction.model_validate_json(item.payload_json)

    if fix.amount is not None:
        try:
            tx.amount = Scored[Decimal](value=Decimal(fix.amount), confidence=1.0)
        except InvalidOperation as exc:
            raise ReviewError("amount is not a number") from exc
    if fix.occurred_at is not None:
        tx.occurred_at = Scored[datetime](value=fix.occurred_at, confidence=1.0)
    if fix.merchant is not None:
        if fix.merchant != tx.merchant.value:
            # The model's category was suggested for the wrong name.
            tx.category = Scored[str]()
        tx.merchant = Scored[str](value=fix.merchant, confidence=1.0)
    if fix.status is not None:
        tx.status = Scored[PaymentStatus](value=fix.status, confidence=1.0)

    if fix.app is not None:
        tx.app = Scored[str](value=fix.app, confidence=1.0)
        # The reviewer's word replaces the evidence from the screen.
        tx.brands = Scored[str](value=fix.app, confidence=1.0)

    # A human looking at the item vouches for fields they did not change,
    # unless the extractor found nothing there (that stays an error).
    for name in ("amount", "occurred_at", "merchant", "status"):
        field = getattr(tx, name)
        if field.value is not None and field.confidence < 1.0:
            field.confidence = 1.0

    result = validate(tx)
    if result.needs_review:
        raise ReviewError(result.reason())

    upload = session.get(Upload, item.upload_id)
    outcome = store_validated(session, upload, tx)

    merchant = tx.merchant.value
    if fix.category and outcome.transaction_id:
        row = session.get(Transaction, outcome.transaction_id)
        row.category, row.category_source = fix.category, "user"
        learn_rule(session, merchant, fix.category)

    item.resolved = True
    session.commit()
    return outcome


def dismiss(session: Session, item: ReviewItem) -> None:
    if item.resolved:
        raise ReviewError("review item is already resolved")
    item.resolved = True
    upload = session.get(Upload, item.upload_id)
    upload.status = "dismissed"
    upload.detail = "dismissed by user"
    session.commit()


__all__ = ["Correction", "ReviewError", "apply_correction", "dismiss", "PaymentStatus"]
