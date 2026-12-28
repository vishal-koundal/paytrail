from datetime import datetime
from decimal import Decimal

import pytest

from app.db import make_engine, make_session_factory
from app.schemas import ExtractedTransaction, PaymentStatus, Scored


@pytest.fixture()
def session():
    factory = make_session_factory(make_engine("sqlite://"))
    with factory() as s:
        yield s


def make_tx(
    amount="250.00",
    when=datetime(2026, 12, 16, 9, 30),
    merchant="Swiggy",
    app="gpay",
    brands=None,  # defaults to the app's own name
    ref="UPI123",
    status=PaymentStatus.SUCCESS,
    conf=0.95,
):
    return ExtractedTransaction(
        amount=Scored[Decimal](value=Decimal(amount), confidence=conf),
        occurred_at=Scored[datetime](value=when, confidence=conf),
        merchant=Scored[str](value=merchant, confidence=conf),
        status=Scored[PaymentStatus](value=status, confidence=conf),
        brands=Scored[str](value=app if brands is None else brands, confidence=conf),
        app=Scored[str](value=app, confidence=conf),
        reference_id=Scored[str](value=ref, confidence=conf),
    )
