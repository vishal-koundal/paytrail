"""Orchestrates ingest -> extract -> validate -> dedupe -> categorize -> store.

Each stage lives in its own module; this file only wires them together and
decides what happens on failure. Nothing is swallowed: every outcome is
recorded on the Upload row with a reason.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .appnames import normalize_app, only_brand, shown_on_screen
from .categorize import LLMClassifier, categorize, seed_rules
from .db import ReviewItem, Transaction, Upload
from .dedupe import find_duplicate, find_reference_conflict, merge_seen_in
from .extract.base import ExtractionError, Extractor
from .schemas import CONFIDENCE_THRESHOLD, ExtractedTransaction
from .validate import validate

MAX_IMAGE_BYTES = 10 * 1024 * 1024
# Uploads that may be processed (again): pending is an API outage or an
# interrupted run, failed is bad model output. The model is non-deterministic,
# so a second attempt can succeed. Every other status is final.
RETRYABLE_STATUSES = ("pending", "failed")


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


def register_upload(session: Session, digest: str, filename: str) -> Upload:
    """Find or create the Upload row and commit it.

    Committing here releases SQLite's write lock before the slow model call.
    """
    for last_try in (False, True):
        upload = session.scalars(select(Upload).where(Upload.content_hash == digest)).first()
        if upload and upload.status not in RETRYABLE_STATUSES:
            return upload
        try:
            if not upload:
                upload = Upload(
                    content_hash=digest,
                    filename=filename,
                    status="pending",
                    detail="extraction has not finished",
                )
                session.add(upload)
            seed_rules(session)
            session.commit()
            return upload
        except IntegrityError:
            # A parallel request inserted the same rows first; look again.
            session.rollback()
            if last_try:
                raise
    raise AssertionError("unreachable")


def claim_upload(session: Session, upload: Upload) -> bool:
    """Take the right to record this upload's result, once.

    Two requests may extract the same image at the same time. The conditional
    update holds the write lock until the caller commits, so only one of them
    stores a result. "processing" is never committed.
    """
    claimed = session.execute(
        update(Upload)
        .where(Upload.id == upload.id, Upload.status.in_(RETRYABLE_STATUSES))
        .values(status="processing")
        .execution_options(synchronize_session=False)
    ).rowcount
    if not claimed:
        session.rollback()
    session.refresh(upload)
    return bool(claimed)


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

    upload = register_upload(session, content_hash(data), filename)
    if upload.status not in RETRYABLE_STATUSES:
        return Outcome(upload.id, "already_processed", upload.detail or "")

    # --- extract (no transaction is open during the model call) ---
    extracted, failure = None, None
    try:
        extracted = extractor.extract(data, filename)
    except ExtractionError as exc:
        failure = exc

    if not claim_upload(session, upload):
        return Outcome(upload.id, "already_processed", upload.detail or "")

    if failure:
        upload.status = "pending" if failure.retryable else "failed"
        upload.detail = str(failure)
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


def trusted_app(extracted: ExtractedTransaction) -> Optional[str]:
    """The app's normalized name, or None (unknown).

    The model's answer counts if it was read well and the brand names on the
    screen support it. Otherwise a single visible brand is taken as the app.
    """
    app, brands = extracted.app, extracted.brands
    name = normalize_app(app.value) if app.confidence >= CONFIDENCE_THRESHOLD else None
    seen = brands.value if brands.confidence >= CONFIDENCE_THRESHOLD else None
    if name and shown_on_screen(name, seen):
        return name
    return only_brand(seen)


def trusted_category(extracted: ExtractedTransaction) -> Optional[str]:
    category = extracted.category
    return category.value if category.confidence >= CONFIDENCE_THRESHOLD else None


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
    app = trusted_app(extracted)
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
    # Rules first. The fallback is the suggestion read with the screenshot, so it
    # needs no second model call; categorize() rejects unknown categories.
    category, source = categorize(
        session, merchant, llm=llm or (lambda _merchant: trusted_category(extracted))
    )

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
