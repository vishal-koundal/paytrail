from datetime import datetime, timedelta
from decimal import Decimal

from app.categorize import UNCATEGORIZED, categorize, learn_rule, seed_rules
from app.db import Transaction, Upload
from app.dedupe import find_duplicate, normalize_merchant

T0 = datetime(2026, 12, 16, 9, 30)


def add_tx(session, **kw):
    up = Upload(content_hash=f"h{session.query(Upload).count()}", filename="x.png")
    session.add(up)
    session.flush()
    defaults = dict(
        upload_id=up.id,
        amount=Decimal("250.00"),
        occurred_at=T0,
        merchant="Swiggy",
        app="gpay",
        reference_id="UPI123",
    )
    defaults.update(kw)
    tx = Transaction(**defaults)
    session.add(tx)
    session.flush()
    return tx


def probe(session, **kw):
    args = dict(
        amount=Decimal("250.00"),
        occurred_at=T0,
        merchant="Swiggy",
        app="phonepe",
        reference_id=None,
    )
    args.update(kw)
    return find_duplicate(session, **args)


def test_normalize_merchant():
    assert normalize_merchant("  SWIGGY*Order #12 ") == "swiggy order 12"


def test_same_reference_id_is_duplicate(session):
    tx = add_tx(session)
    assert probe(session, reference_id="UPI123", amount=Decimal("1")).id == tx.id


def test_cross_app_same_payment_is_duplicate(session):
    tx = add_tx(session, reference_id=None)
    assert probe(session, occurred_at=T0 + timedelta(minutes=2)).id == tx.id


def test_same_app_repeat_is_not_duplicate(session):
    add_tx(session, reference_id=None)
    assert probe(session, app="gpay") is None


def test_outside_time_window_is_not_duplicate(session):
    add_tx(session, reference_id=None)
    assert probe(session, occurred_at=T0 + timedelta(minutes=30)) is None


def test_different_amount_is_not_duplicate(session):
    add_tx(session, reference_id=None)
    assert probe(session, amount=Decimal("251.00")) is None


def test_seed_rule_categorizes(session):
    seed_rules(session)
    assert categorize(session, "SWIGGY INSTAMART") == ("Food", "rule")


def test_unknown_merchant_is_uncategorized(session):
    seed_rules(session)
    assert categorize(session, "Ramesh Tea Stall") == (UNCATEGORIZED, "none")


def test_llm_fallback_is_marked(session):
    seed_rules(session)
    assert categorize(session, "Ramesh Tea Stall", llm=lambda m: "Food") == ("Food", "llm")


def test_llm_invalid_category_is_ignored(session):
    assert categorize(session, "X", llm=lambda m: "Spaceships") == (UNCATEGORIZED, "none")


def test_correction_creates_rule_that_overrides_seed(session):
    seed_rules(session)
    learn_rule(session, "Swiggy", "Groceries")
    assert categorize(session, "Swiggy") == ("Groceries", "rule")


def test_learned_rule_applies_next_time(session):
    learn_rule(session, "Ramesh Tea Stall", "Food")
    assert categorize(session, "RAMESH TEA STALL #2") == ("Food", "rule")
