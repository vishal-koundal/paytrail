from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.extract.base import ExtractionError
from app.extract.mock import MockExtractor
from app.main import create_app
from app.schemas import PaymentStatus

from .conftest import make_tx


def client(extractor):
    return TestClient(create_app(extractor=extractor, db_url="sqlite://"))


def post(c, name, content):
    return c.post("/api/uploads", files=[("files", (name, content, "image/png"))]).json()[0]


def test_upload_then_ledger_and_summary():
    c = client(MockExtractor(default=make_tx(amount="300.00")))
    assert post(c, "a.png", b"img")["status"] == "accepted"
    txs = c.get("/api/transactions").json()
    assert len(txs) == 1 and txs[0]["category"] == "Food"
    assert c.get("/api/summary").json()["total"] == "300.00"


def test_duplicate_upload_is_reported_not_double_counted():
    c = client(MockExtractor(default=make_tx()))
    post(c, "a.png", b"img")
    assert post(c, "a.png", b"img")["status"] == "already_processed"
    assert len(c.get("/api/transactions").json()) == 1


def test_empty_file_is_rejected_cleanly():
    c = client(MockExtractor(default=make_tx()))
    assert post(c, "e.png", b"")["status"] == "rejected"


def test_review_flow_fix_amount_and_learn_rule():
    # Blurry screenshot: amount unreadable, merchant unknown to the rules.
    bad = make_tx(merchant="Ramesh Tea Stall", conf=0.4)
    c = client(MockExtractor(default=bad))
    out = post(c, "blur.png", b"blur")
    assert out["status"] == "needs_review"
    assert c.get("/api/transactions").json() == []

    item = c.get("/api/review").json()[0]
    r = c.post(
        f"/api/review/{item['id']}/resolve",
        json={"amount": "40", "category": "Food"},
    )
    assert r.status_code == 200
    tx = c.get("/api/transactions").json()[0]
    assert tx["amount"] == "40.00" and tx["category_source"] == "user"
    assert c.get("/api/review").json() == []

    # The correction taught a rule: the same merchant is now auto-categorized.
    c.app.state.extractor = MockExtractor(
        default=make_tx(merchant="RAMESH TEA STALL", ref="UPI999",
                        when=datetime(2026, 12, 15, 8, 0))
    )
    out2 = post(c, "next.png", b"next")
    assert out2["status"] == "accepted"
    newest = [t for t in c.get("/api/transactions").json() if t["id"] == out2["transaction_id"]][0]
    assert newest["category"] == "Food" and newest["category_source"] == "rule"


def test_recategorize_from_ledger_teaches_rule():
    c = client(MockExtractor(default=make_tx(merchant="Ramesh Tea Stall")))
    tx_id = post(c, "a.png", b"one")["transaction_id"]
    assert c.get("/api/transactions").json()[0]["category"] == "Uncategorized"

    r = c.patch(f"/api/transactions/{tx_id}/category", json={"category": "Food"})
    assert r.status_code == 200
    assert c.get("/api/transactions").json()[0]["category_source"] == "user"

    c.app.state.extractor = MockExtractor(
        default=make_tx(merchant="Ramesh Tea Stall", ref="UPI777",
                        when=datetime(2026, 12, 10, 8, 0))
    )
    nxt = post(c, "b.png", b"two")
    row = [t for t in c.get("/api/transactions").json() if t["id"] == nxt["transaction_id"]][0]
    assert row["category"] == "Food" and row["category_source"] == "rule"


def test_recategorize_rejects_unknown_category_and_missing_tx():
    c = client(MockExtractor(default=make_tx()))
    tx_id = post(c, "a.png", b"one")["transaction_id"]
    assert c.patch(f"/api/transactions/{tx_id}/category", json={"category": "Spaceships"}).status_code == 422
    assert c.patch("/api/transactions/999/category", json={"category": "Food"}).status_code == 404


def test_resolve_with_invalid_amount_is_422():
    c = client(MockExtractor(default=make_tx(conf=0.4)))
    post(c, "blur.png", b"blur")
    item = c.get("/api/review").json()[0]
    r = c.post(f"/api/review/{item['id']}/resolve", json={"amount": "-5"})
    assert r.status_code == 422
    assert c.get("/api/transactions").json() == []


def test_resolve_twice_is_rejected():
    c = client(MockExtractor(default=make_tx(conf=0.4)))
    post(c, "blur.png", b"blur")
    item = c.get("/api/review").json()[0]
    assert c.post(f"/api/review/{item['id']}/resolve", json={}).status_code == 200
    assert c.post(f"/api/review/{item['id']}/resolve", json={}).status_code == 422


def test_unknown_review_item_is_404():
    c = client(MockExtractor(default=make_tx()))
    assert c.post("/api/review/999/resolve", json={}).status_code == 404


def test_outage_keeps_upload_pending_and_visible():
    c = client(MockExtractor(default=ExtractionError("503", retryable=True)))
    assert post(c, "a.png", b"img")["status"] == "pending"
    pend = c.get("/api/pending").json()
    assert len(pend) == 1 and pend[0]["status"] == "pending"


def test_dashboard_page_served():
    c = client(MockExtractor(default=make_tx()))
    r = c.get("/")
    assert r.status_code == 200 and "PayTrail" in r.text


@pytest.mark.parametrize("status", [None, PaymentStatus.FAILED, PaymentStatus.PENDING])
def test_reviewer_can_correct_the_status(status):
    c = client(MockExtractor(default=make_tx(status=status)))
    assert post(c, "a.png", b"img")["status"] == "needs_review"
    item = c.get("/api/review").json()[0]
    # Saving without fixing the status must not slip it into the ledger.
    assert c.post(f"/api/review/{item['id']}/resolve", json={}).status_code == 422

    r = c.post(f"/api/review/{item['id']}/resolve", json={"status": "success"})
    assert r.status_code == 200
    assert len(c.get("/api/transactions").json()) == 1
    assert c.get("/api/review").json() == []


def test_bank_app_is_kept_and_unsure_app_is_unknown():
    c = client(MockExtractor(default=make_tx(app="HDFC Bank")))
    post(c, "a.png", b"one")
    assert c.get("/api/transactions").json()[0]["seen_in"] == "HDFC Bank"

    unsure = make_tx(app="gpay", ref="UPI2", amount="10", when=datetime(2026, 12, 1))
    unsure.app.confidence = unsure.brands.confidence = 0.4
    c.app.state.extractor = MockExtractor(default=unsure)
    assert post(c, "b.png", b"two")["status"] == "accepted"
    assert c.get("/api/transactions").json()[1]["seen_in"] is None


def test_app_can_be_corrected_in_ledger_and_review():
    c = client(MockExtractor(default=make_tx(app="gpay")))
    tx_id = post(c, "a.png", b"one")["transaction_id"]
    url = f"/api/transactions/{tx_id}/app"
    assert c.patch(url, json={"app": "Axis Mobile"}).status_code == 200
    assert c.get("/api/transactions").json()[0]["seen_in"] == "Axis Mobile"
    assert c.patch(url, json={"app": "  "}).status_code == 422
    assert c.patch("/api/transactions/999/app", json={"app": "GPay"}).status_code == 404

    c.app.state.extractor = MockExtractor(default=make_tx(conf=0.4, ref="UPI2", amount="10"))
    item = post(c, "b.png", b"two")["review_id"]
    c.post(f"/api/review/{item}/resolve", json={"app": "Google Pay"})
    assert {t["seen_in"] for t in c.get("/api/transactions").json()} == {"Axis Mobile", "gpay"}
