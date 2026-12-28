from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.categorize import UNCATEGORIZED, categorize, learn_rule, seed_rules
from app.db import Rule, Transaction, Upload
from app.dedupe import find_duplicate, find_reference_conflict, merge_seen_in, normalize_merchant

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
    # The merchant and time may be shown differently; the reference decides.
    dup = probe(session, reference_id="UPI123", merchant="Other", occurred_at=T0 + timedelta(days=1))
    assert dup.id == tx.id


def test_same_reference_id_with_other_amount_is_a_conflict(session):
    tx = add_tx(session)
    one, same = Decimal("1.00"), Decimal("250.00")
    assert probe(session, reference_id="UPI123", amount=one) is None
    assert find_reference_conflict(session, amount=one, reference_id="UPI123").id == tx.id
    assert find_reference_conflict(session, amount=same, reference_id="UPI123") is None
    assert find_reference_conflict(session, amount=one, reference_id=None) is None


def test_cross_app_same_payment_is_duplicate(session):
    tx = add_tx(session, reference_id=None)
    assert probe(session, occurred_at=T0 + timedelta(minutes=2)).id == tx.id


def test_bank_app_and_upi_app_are_merged_and_both_listed(session):
    tx = add_tx(session, app="HDFC Bank", seen_in="HDFC Bank", reference_id=None)
    assert probe(session, app="hdfc bank") is None  # the same app, a real repeat
    assert probe(session, app="gpay").id == tx.id
    merge_seen_in(tx, "hdfc bank")
    merge_seen_in(tx, "gpay")
    assert tx.seen_in == "HDFC Bank,gpay"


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


def test_normalize_keeps_non_latin_names():
    assert normalize_merchant("  रमेश चाय! ") == "रमेश चाय"


def test_different_hindi_merchants_are_not_duplicates(session):
    add_tx(session, merchant="रमेश", reference_id=None)
    assert probe(session, merchant="सुरेश") is None
    assert probe(session, merchant="रमेश") is not None


def test_hindi_correction_only_affects_that_merchant(session):
    seed_rules(session)
    learn_rule(session, "रमेश चाय", "Health")
    assert categorize(session, "रमेश चाय") == ("Health", "rule")
    assert categorize(session, "Swiggy") == ("Food", "rule")
    assert categorize(session, "Total Stranger") == (UNCATEGORIZED, "none")


def test_names_without_letters_never_match(session):
    assert learn_rule(session, "🙏", "Health") is None
    add_tx(session, merchant="🙏", reference_id=None)
    assert probe(session, merchant="***") is None
    # A blank rule left in an existing database is ignored.
    session.add(Rule(merchant_pattern="", category="Health", created_from_correction=True))
    session.flush()
    assert categorize(session, "Total Stranger") == (UNCATEGORIZED, "none")


@pytest.mark.parametrize(
    "merchant,expected",
    [
        ("Ola", "Transport"),
        ("Ola Cabs", "Transport"),
        ("Motorola Store", UNCATEGORIZED),
        ("Coca Cola Depot", UNCATEGORIZED),
        ("Metropolis Labs", UNCATEGORIZED),
        ("AMAZONPAY", "Shopping"),
        ("Jio Recharge", "Bills"),
        ("Jio Mart", "Groceries"),
        ("Sharma Karyana Store", "Groceries"),
    ],
)
def test_seed_rules_match_words_not_fragments(session, merchant, expected):
    seed_rules(session)
    assert categorize(session, merchant)[0] == expected


def test_learned_rule_does_not_match_a_longer_name(session):
    learn_rule(session, "Ram", "Transfers")
    assert categorize(session, "Ram Kumar") == ("Transfers", "rule")
    assert categorize(session, "Ramesh Tea Stall") == (UNCATEGORIZED, "none")
