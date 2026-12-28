"""Uploads run in parallel threads, so these tests use a real SQLite file."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app.db import ReviewItem, Rule, Transaction, Upload, make_engine, make_session_factory
from app.extract.base import ExtractionError
from app.extract.mock import MockExtractor
from app.pipeline import process_upload
from app.review import dismiss

from .conftest import make_tx


@pytest.fixture()
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    yield make_session_factory(engine)
    engine.dispose()


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_database_is_writable_while_the_model_is_slow(factory):
    with factory() as s:
        blurry = MockExtractor(default=make_tx(conf=0.4))
        review_id = process_upload(s, blurry, b"blurry", "b.png").review_id

    def dismiss_meanwhile(_filename):
        with factory() as other:
            dismiss(other, other.get(ReviewItem, review_id))

    slow = MockExtractor(default=make_tx(), on_call=dismiss_meanwhile)
    with factory() as s:
        assert process_upload(s, slow, b"slow", "s.png").status == "accepted"
        assert s.get(ReviewItem, review_id).resolved


def test_same_image_uploaded_in_parallel_is_stored_once(factory):
    # The barrier makes both requests reach the model before either stores.
    both = Barrier(2, timeout=10)
    # Without a reference id, dedupe would not catch a same-app repeat.
    ex = MockExtractor(default=make_tx(ref=None), on_call=lambda _f: both.wait())

    def run(_):
        with factory() as s:
            return process_upload(s, ex, b"same", "a.png").status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, range(2))) == ["accepted", "already_processed"]
    with factory() as s:
        assert count(s, Upload) == 1 and count(s, Transaction) == 1


def test_late_failure_does_not_overwrite_a_stored_result(factory):
    def succeed_meanwhile(_filename):
        with factory() as other:
            process_upload(other, MockExtractor(default=make_tx()), b"same", "a.png")

    bad = MockExtractor(default=ExtractionError("503", retryable=True), on_call=succeed_meanwhile)
    with factory() as s:
        assert process_upload(s, bad, b"same", "a.png").status == "already_processed"
    with factory() as s:
        assert s.scalars(select(Upload)).one().status == "accepted"


def test_crash_in_the_extractor_leaves_the_upload_retryable(factory):
    def crash(_filename):
        raise RuntimeError("bug")

    with factory() as s, pytest.raises(RuntimeError):
        process_upload(s, MockExtractor(default=make_tx(), on_call=crash), b"x", "a.png")
    with factory() as s:
        assert s.scalars(select(Upload)).one().status == "pending"
        assert process_upload(s, MockExtractor(default=make_tx()), b"x", "a.png").status == "accepted"
        assert count(s, Rule) > 0
