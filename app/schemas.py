"""Typed contracts shared by all pipeline stages.

Everything coming out of the LLM is parsed into these models before it is
trusted. Each extracted field carries its own confidence score.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Generic, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

# Items with any critical field below this confidence go to the review queue.
CONFIDENCE_THRESHOLD = 0.75


UNCATEGORIZED = "Uncategorized"

CATEGORIES = [
    "Food",
    "Groceries",
    "Transport",
    "Shopping",
    "Bills",
    "Entertainment",
    "Health",
    "Transfers",
    UNCATEGORIZED,
]


class Scored(BaseModel, Generic[T]):
    """A value paired with the extractor's confidence in it (0..1)."""

    value: Optional[T] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class PaymentStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    PENDING = "pending"


class ExtractedTransaction(BaseModel):
    """Untrusted structured output of the extraction stage."""

    amount: Scored[Decimal] = Field(default_factory=Scored)
    occurred_at: Scored[datetime] = Field(default_factory=Scored)
    merchant: Scored[str] = Field(default_factory=Scored)
    status: Scored[PaymentStatus] = Field(default_factory=Scored)
    # Brand names visible on the screen: the evidence that `app` is checked against.
    brands: Scored[str] = Field(default_factory=Scored)
    app: Scored[str] = Field(default_factory=Scored)
    reference_id: Scored[str] = Field(default_factory=Scored)
    # The model's suggestion, used only when no rule matches the merchant.
    category: Scored[str] = Field(default_factory=Scored)


class ValidationResult(BaseModel):
    ok: bool
    # Hard failures: the data is not usable as a ledger entry.
    errors: list[str] = Field(default_factory=list)
    # Fields that are plausible but not trustworthy enough to auto-accept.
    low_confidence: list[str] = Field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.errors or self.low_confidence)

    def reason(self) -> str:
        parts = [*self.errors]
        if self.low_confidence:
            parts.append("low confidence: " + ", ".join(self.low_confidence))
        return "; ".join(parts)
