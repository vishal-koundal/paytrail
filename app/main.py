"""FastAPI app: upload screenshots, browse the ledger, resolve the review queue."""
from __future__ import annotations

import json
import os
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from pydantic import BaseModel

from .appnames import normalize_app
from .categorize import CATEGORIES, learn_rule
from .db import ReviewItem, Transaction, Upload, make_engine, make_session_factory
from .extract.base import ExtractionError, Extractor
from .pipeline import process_upload
from .review import Correction, ReviewError, apply_correction, dismiss

STATIC = Path(__file__).parent / "static"


class CategoryChange(BaseModel):
    category: str


class AppChange(BaseModel):
    app: str


class MissingKeyExtractor:
    """Used when no API key is configured: uploads stay pending, never lost."""

    def __init__(self, reason: str = "no API key set (ANTHROPIC_API_KEY, GEMINI_API_KEY or OPENROUTER_API_KEY)"):
        self.reason = reason

    def extract(self, image_bytes: bytes, filename: str):
        raise ExtractionError(f"{self.reason}; upload kept pending", retryable=True)


def default_extractor() -> Extractor:
    """Pick the vision provider from the environment.

    PAYTRAIL_PROVIDER=claude|gemini|openrouter forces a choice. Otherwise the
    first provider with an API key is used, in the order Anthropic, Gemini,
    OpenRouter. Misconfiguration never crashes the app: uploads wait as pending.
    """
    from .extract.gemini import api_key_from_env as gemini_key

    provider = os.environ.get("PAYTRAIL_PROVIDER", "").lower()
    if not provider:
        if os.environ.get("ANTHROPIC_API_KEY"):
            provider = "claude"
        elif gemini_key():
            provider = "gemini"
        elif os.environ.get("OPENROUTER_API_KEY"):
            provider = "openrouter"
    try:
        if provider == "claude":
            from .extract.claude import ClaudeExtractor

            return ClaudeExtractor()
        if provider == "gemini":
            from .extract.gemini import GeminiExtractor

            return GeminiExtractor()
        if provider == "openrouter":
            from .extract.openrouter import OpenRouterExtractor

            return OpenRouterExtractor()
    except ExtractionError as exc:
        return MissingKeyExtractor(str(exc))
    return MissingKeyExtractor()


def create_app(extractor: Optional[Extractor] = None, db_url: Optional[str] = None) -> FastAPI:
    app = FastAPI(title="PayTrail")
    factory = make_session_factory(make_engine(db_url))
    app.state.extractor = extractor or default_extractor()

    def get_session():
        with factory() as session:
            yield session

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/categories")
    def categories():
        return CATEGORIES

    @app.post("/api/uploads")
    def upload(files: list[UploadFile] = File(...), session: Session = Depends(get_session)):
        results = []
        for f in files:
            data = f.file.read()
            try:
                out = process_upload(session, app.state.extractor, data, f.filename or "upload")
            except ValueError as exc:
                results.append({"filename": f.filename, "status": "rejected", "detail": str(exc)})
                continue
            results.append(
                {
                    "filename": f.filename,
                    "status": out.status,
                    "detail": out.detail,
                    "transaction_id": out.transaction_id,
                    "review_id": out.review_id,
                }
            )
        return results

    @app.get("/api/transactions")
    def transactions(session: Session = Depends(get_session)):
        rows = session.scalars(select(Transaction).order_by(Transaction.occurred_at.desc()))
        return [
            {
                "id": t.id,
                "amount": str(t.amount),
                "occurred_at": t.occurred_at.isoformat(),
                "merchant": t.merchant,
                "category": t.category,
                "category_source": t.category_source,
                "seen_in": t.seen_in,
                "confidence": round(t.confidence, 2),
            }
            for t in rows
        ]

    @app.patch("/api/transactions/{tx_id}/category")
    def recategorize(tx_id: int, body: CategoryChange, session: Session = Depends(get_session)):
        if body.category not in CATEGORIES:
            raise HTTPException(422, f"unknown category: {body.category}")
        tx = session.get(Transaction, tx_id)
        if not tx:
            raise HTTPException(404, "transaction not found")
        tx.category, tx.category_source = body.category, "user"
        learn_rule(session, tx.merchant, body.category)
        session.commit()
        return {"id": tx.id, "category": tx.category}

    @app.patch("/api/transactions/{tx_id}/app")
    def change_app(tx_id: int, body: AppChange, session: Session = Depends(get_session)):
        tx = session.get(Transaction, tx_id)
        if not tx:
            raise HTTPException(404, "transaction not found")
        if "," in (tx.seen_in or ""):
            raise HTTPException(422, "this payment was seen in several apps")
        name = normalize_app(body.app)
        if not name:
            raise HTTPException(422, "enter the name of the app")
        tx.app = tx.seen_in = name
        session.commit()
        return {"id": tx.id, "seen_in": tx.seen_in}

    @app.get("/api/review")
    def review_queue(session: Session = Depends(get_session)):
        items = session.scalars(
            select(ReviewItem).where(ReviewItem.resolved.is_(False)).order_by(ReviewItem.id)
        )
        return [
            {"id": i.id, "reason": i.reason, "extracted": json.loads(i.payload_json)}
            for i in items
        ]

    @app.post("/api/review/{item_id}/resolve")
    def resolve(item_id: int, fix: Correction, session: Session = Depends(get_session)):
        item = session.get(ReviewItem, item_id)
        if not item:
            raise HTTPException(404, "review item not found")
        try:
            out = apply_correction(session, item, fix)
        except ReviewError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"status": out.status, "transaction_id": out.transaction_id}

    @app.post("/api/review/{item_id}/dismiss")
    def dismiss_item(item_id: int, session: Session = Depends(get_session)):
        item = session.get(ReviewItem, item_id)
        if not item:
            raise HTTPException(404, "review item not found")
        try:
            dismiss(session, item)
        except ReviewError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"status": "dismissed"}

    @app.get("/api/pending")
    def pending(session: Session = Depends(get_session)):
        rows = session.scalars(select(Upload).where(Upload.status.in_(["pending", "failed"])))
        return [{"id": u.id, "filename": u.filename, "status": u.status, "detail": u.detail}
                for u in rows]

    @app.get("/api/summary")
    def summary(session: Session = Depends(get_session)):
        by_cat: dict[str, Decimal] = defaultdict(Decimal)
        total = Decimal("0")
        for t in session.scalars(select(Transaction)):
            by_cat[t.category] += t.amount
            total += t.amount
        return {
            "total": str(total),
            "by_category": {k: str(v) for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])},
            "review_count": len(
                session.scalars(select(ReviewItem).where(ReviewItem.resolved.is_(False))).all()
            ),
        }

    return app


app = create_app()
