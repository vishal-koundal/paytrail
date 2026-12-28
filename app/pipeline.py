"""Orchestrates ingest -> extract -> validate -> dedupe -> categorize -> store.

Each stage lives in its own module; this file only wires them together and
decides what happens on failure. Nothing is swallowed: every outcome is
recorded on the Upload row with a reason.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .categorize import LLMClassifier, categorize, seed_rules
from .db import ReviewItem, Transaction, Upload
from .dedupe import find_duplicate, find_reference_conflict, merge_seen_in
from .extract.base import ExtractionError, Extractor
from .schemas import CONFIDENCE_THRESHOLD, ExtractedTransaction
from .validate import validate

MAX_IMAGE_BYTES = 10 * 1024 * 1024


@dataclass
class Outcome:
    upload_id: int
    # accepted | merged | needs_review | failed | pending | already_processed
    status: str
    detail: str = ""
    transaction_id: Optional[int] = None
    review_id: Optional[int] = None


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def process_upload(
    session: Session,
    extractor: Extractor,
    data: bytes,
    filename: str,
    llm: Optional[LLMClassifier] = None,
) -> Outcome:
    # --- ingest (idempotent on content hash) ---
    if not data:
        raise ValueError("empty upload")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("image is larger than 10 MB")

    digest = content_hash(data)
    existing = session.scalars(select(Upload).where(Upload.content_hash == digest)).first()
    # pending (API outage) and failed (bad model output) uploads may be retried
    # by uploading the same image again; the model is non-deterministic, so a
    # second attempt can succeed. Everything else is final.
    if existing and existing.status not in ("pending", "failed"):
        return Outcome(existing.id, "already_processed", existing.detail or "")
    upload = existing or Upload(content_hash=digest, filename=filename)
    if not existing:
        session.add(upload)
        session.flush()
    seed_rules(session)

    # --- extract ---
    try:
        extracted = extractor.extract(data, filename)
    except ExtractionError as exc:
        upload.status = "pending" if exc.retryable else "failed"
        upload.detail = str(exc)
        session.commit()
        return Outcome(upload.id, upload.status, upload.detail)

    # --- validate ---
    result = validate(extracted)
    if result.needs_review:
        return queue_for_review(session, upload, extracted, result.reason())

    conflict = find_reference_conflict(
        session, amount=extracted.amount.value, reference_id=trusted_reference(extracted)
    )
    if conflict:
        reason = (
            f"same reference id as transaction {conflict.id} ({conflict.merchant}, "
            f"{conflict.amount}) but a different amount"
        )
        return queue_for_review(session, upload, extracted, reason)

    return store_validated(session, upload, extracted, llm=llm)


def trusted_reference(extracted: ExtractedTransaction) -> Optional[str]:
    """The reference id, or None if it was read too poorly to merge or store."""
    ref = extracted.reference_id
    return ref.value if ref.confidence >= CONFIDENCE_THRESHOLD else None


def queue_for_review(
    session: Session, upload: Upload, extracted: ExtractedTransaction, reason: str
) -> Outcome:
    upload.status = "needs_review"
    upload.detail = reason
    item = ReviewItem(
        upload_id=upload.id, reason=reason, payload_json=extracted.model_dump_json()
    )
    session.add(item)
    session.commit()
    return Outcome(upload.id, "needs_review", reason, review_id=item.id)


def store_validated(session: Session, upload: Upload, extracted, llm=None) -> Outcome:
    """Dedupe, categorize and store an already-validated extraction."""
    amount = extracted.amount.value
    when = extracted.occurred_at.value.replace(tzinfo=None)
    merchant = extracted.merchant.value.strip()
    app = extracted.app.value
    ref = trusted_reference(extracted)

    # --- dedupe ---
    dup = find_duplicate(
        session,
        amount=amount,
        occurred_at=when,
        merchant=merchant,
        app=app,
        reference_id=ref,
    )
    if dup:
        merge_seen_in(dup, app)
        upload.status = "accepted"
        upload.detail = f"merged into transaction {dup.id}"
        session.commit()
        return Outcome(upload.id, "merged", upload.detail, transaction_id=dup.id)

    # --- categorize ---
    category, source = categorize(session, merchant, llm=llm)

    # --- store ---
    confidence = min(
        f.confidence
        for f in (extracted.amount, extracted.occurred_at, extracted.merchant, extracted.status)
    )
    tx = Transaction(
        upload_id=upload.id,
        amount=amount,
        occurred_at=when,
        merchant=merchant,
        category=category,
        category_source=source,
        app=app,
        reference_id=ref,
        status=extracted.status.value.value,
        confidence=confidence,
        seen_in=app,
    )
    session.add(tx)
    upload.status = "accepted"
    upload.detail = ""
    session.commit()
    return Outcome(upload.id, "accepted", transaction_id=tx.id)
