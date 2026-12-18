from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.db import ReviewItem, Transaction, Upload
from app.extract.base import ExtractionError
from app.extract.mock import MockExtractor
from app.pipeline import process_upload

from .conftest import make_tx


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_clean_upload_is_accepted_and_categorized(session):
    ex = MockExtractor(default=make_tx())
    out = process_upload(session, ex, b"img1", "a.png")
    assert out.status == "accepted"
    tx = session.get(Transaction, out.transaction_id)
    assert tx.category == "Food" and tx.category_source == "rule"


def test_same_image_twice_is_idempotent(session):
    ex = MockExtractor(default=make_tx())
    process_upload(session, ex, b"img1", "a.png")
    out = process_upload(session, ex, b"img1", "a.png")
    assert out.status == "already_processed"
    assert count(session, Transaction) == 1
    assert len(ex.calls) == 1  # the model is not called again


def test_low_confidence_goes_to_review_not_ledger(session):
    ex = MockExtractor(default=make_tx(conf=0.4))
    out = process_upload(session, ex, b"blurry", "b.png")
    assert out.status == "needs_review"
    assert count(session, Transaction) == 0
    assert count(session, ReviewItem) == 1


def test_failed_payment_is_not_counted(session):
    from app.schemas import PaymentStatus

    ex = MockExtractor(default=make_tx(status=PaymentStatus.FAILED))
    out = process_upload(session, ex, b"f", "f.png")
    assert out.status == "needs_review" and count(session, Transaction) == 0


def test_same_payment_in_two_apps_is_merged(session):
    a = make_tx(app="gpay", ref=None)
    b = make_tx(app="phonepe", ref=None, when=datetime(2026, 12, 16, 9, 32))
    process_upload(session, MockExtractor(default=a), b"one", "gpay.png")
    out = process_upload(session, MockExtractor(default=b), b"two", "phonepe.png")
    assert out.status == "merged"
    assert count(session, Transaction) == 1
    tx = session.scalars(select(Transaction)).one()
    assert tx.seen_in == "gpay,phonepe"


def test_bad_model_output_is_recorded_as_failed(session):
    ex = MockExtractor(default=ExtractionError("model did not return valid JSON"))
    out = process_upload(session, ex, b"x", "x.png")
    assert out.status == "failed"
    assert session.get(Upload, out.upload_id).detail.startswith("model did not")


def test_api_outage_leaves_upload_pending_and_retry_succeeds(session):
    down = MockExtractor(default=ExtractionError("503", retryable=True))
    out = process_upload(session, down, b"same", "a.png")
    assert out.status == "pending"

    up = MockExtractor(default=make_tx())
    out = process_upload(session, up, b"same", "a.png")
    assert out.status == "accepted"
    assert count(session, Upload) == 1  # same row reused, no duplicate upload
    assert count(session, Transaction) == 1


def test_failed_upload_can_be_retried_with_same_image(session):
    bad = MockExtractor(default=ExtractionError("model did not return valid JSON"))
    assert process_upload(session, bad, b"flaky", "a.png").status == "failed"

    good = MockExtractor(default=make_tx())
    out = process_upload(session, good, b"flaky", "a.png")
    assert out.status == "accepted"
    assert count(session, Upload) == 1


def test_dismissed_upload_is_not_reprocessed(session):
    from app.review import dismiss

    ex = MockExtractor(default=make_tx(conf=0.4))
    out = process_upload(session, ex, b"junk", "j.png")
    dismiss(session, session.get(ReviewItem, out.review_id))

    again = process_upload(session, ex, b"junk", "j.png")
    assert again.status == "already_processed"
    assert len(ex.calls) == 1


def test_empty_upload_rejected(session):
    import pytest

    with pytest.raises(ValueError):
        process_upload(session, MockExtractor(default=make_tx()), b"", "e.png")
