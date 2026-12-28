"""Dedupe stage: detect the same payment reported by more than one app.

Order of evidence:
1. Same UPI reference id and same amount (strong). The same reference with a
   different amount is a conflict: one of them was misread, so a human decides.
2. Same amount + same normalized merchant within a short time window, seen in
   a *different* app (heuristic; two apps rarely log identical payments twice
   unless it is the same payment).
"""
from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .appnames import same_app
from .db import Transaction

TIME_WINDOW = timedelta(minutes=5)


def normalize_merchant(name: str) -> str:
    """Lowercase, and keep only letters, marks and digits of any script.

    Combining marks matter: Hindi vowel signs are marks, not letters. Joiners
    (category Cf) are invisible and dropped. The result is empty when the name
    has no usable characters, and an empty name must never be matched on.
    """
    out = []
    for ch in unicodedata.normalize("NFKC", name).lower():
        kind = unicodedata.category(ch)
        if kind[0] in "LMN":
            out.append(ch)
        elif kind != "Cf":
            out.append(" ")
    return " ".join("".join(out).split())


def find_duplicate(
    session: Session,
    *,
    amount: Decimal,
    occurred_at: datetime,
    merchant: str,
    app: Optional[str],
    reference_id: Optional[str],
) -> Optional[Transaction]:
    if reference_id:
        match = session.scalars(
            select(Transaction).where(
                Transaction.reference_id == reference_id,
                Transaction.amount == amount,
            )
        ).first()
        if match:
            return match

    lo, hi = occurred_at - TIME_WINDOW, occurred_at + TIME_WINDOW
    candidates = session.scalars(
        select(Transaction).where(
            Transaction.amount == amount,
            Transaction.occurred_at >= lo,
            Transaction.occurred_at <= hi,
        )
    ).all()
    wanted = normalize_merchant(merchant)
    if not wanted:
        return None
    for c in candidates:
        if normalize_merchant(c.merchant) != wanted:
            continue
        # Heuristic match only counts across different apps; two identical
        # payments in the same app within minutes are genuine repeats.
        if app and c.app and not same_app(app, c.app):
            return c
    return None


def find_reference_conflict(
    session: Session, *, amount: Decimal, reference_id: Optional[str]
) -> Optional[Transaction]:
    """Return a transaction with this reference id if none has this amount."""
    if not reference_id:
        return None
    rows = session.scalars(
        select(Transaction).where(Transaction.reference_id == reference_id)
    ).all()
    if any(r.amount == amount for r in rows):
        return None
    return rows[0] if rows else None


def merge_seen_in(existing: Transaction, app: Optional[str]) -> None:
    apps = set(filter(None, (existing.seen_in or existing.app or "").split(",")))
    if app and not any(same_app(app, a) for a in apps):
        apps.add(app)
    existing.seen_in = ",".join(sorted(apps))
