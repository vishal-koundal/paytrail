"""Categorize stage: rules first, optional LLM fallback, learn from corrections."""
from __future__ import annotations

from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Rule
from .dedupe import normalize_merchant
from .schemas import CATEGORIES, UNCATEGORIZED

# Seed rules: words in the normalized merchant name -> category.
SEED_RULES = {
    "swiggy": "Food",
    "zomato": "Food",
    "dominos": "Food",
    "blinkit": "Groceries",
    "bigbasket": "Groceries",
    "zepto": "Groceries",
    "uber": "Transport",
    "ola": "Transport",
    "irctc": "Transport",
    "metro": "Transport",
    "amazon": "Shopping",
    "flipkart": "Shopping",
    "myntra": "Shopping",
    "jio": "Bills",
    "airtel": "Bills",
    "electricity": "Bills",
    "netflix": "Entertainment",
    "spotify": "Entertainment",
    "bookmyshow": "Entertainment",
    "apollo": "Health",
    "pharmacy": "Health",
    "olacabs": "Transport",
    "uberindia": "Transport",
    "jiomart": "Groceries",
    "jio mart": "Groceries",
    "kirana": "Groceries",
    "karyana": "Groceries",
    "kiryana": "Groceries",
    "general store": "Groceries",
    "supermarket": "Groceries",
    "restaurant": "Food",
    "dhaba": "Food",
    "medical store": "Health",
    "hospital": "Health",
}

# Seed names this long may also start a longer word ("amazonpay"). Shorter ones
# must match whole words, or "ola" would match "olay" and "metro" "metropolis".
MIN_PREFIX_LENGTH = 6

# An optional fallback classifier: merchant -> category or None.
LLMClassifier = Callable[[str], Optional[str]]


def seed_rules(session: Session) -> None:
    existing = set(session.scalars(select(Rule.merchant_pattern)))
    for pattern, category in SEED_RULES.items():
        if pattern not in existing:
            session.add(Rule(merchant_pattern=pattern, category=category))
    session.flush()


def _matches(pattern: str, name: str) -> bool:
    """Match whole words, never the middle of a word. Both are normalized."""
    if not pattern:
        return False
    if f" {pattern} " in f" {name} ":
        return True
    may_be_prefix = pattern in SEED_RULES and len(pattern) >= MIN_PREFIX_LENGTH
    return may_be_prefix and f" {pattern}" in f" {name}"


def categorize(
    session: Session,
    merchant: str,
    llm: Optional[LLMClassifier] = None,
) -> tuple[str, str]:
    """Return (category, source) where source is rule | llm | none.

    User-learned rules win over seed rules; within a group the longest
    pattern wins so that specific rules beat generic ones.
    """
    name = normalize_merchant(merchant)
    rules = session.scalars(select(Rule)).all()
    hits = [r for r in rules if _matches(r.merchant_pattern, name)]
    if hits:
        hits.sort(
            key=lambda r: (r.created_from_correction, len(r.merchant_pattern)),
            reverse=True,
        )
        return hits[0].category, "rule"

    if llm is not None:
        guess = llm(merchant)
        if guess in CATEGORIES and guess != UNCATEGORIZED:
            return guess, "llm"
    return UNCATEGORIZED, "none"


def learn_rule(session: Session, merchant: str, category: str) -> Optional[Rule]:
    """Create or update a rule from a user correction.

    Returns None when the name has nothing to match on (for example only
    emoji): an empty pattern would match every merchant.
    """
    pattern = normalize_merchant(merchant)
    if not pattern:
        return None
    rule = session.scalars(select(Rule).where(Rule.merchant_pattern == pattern)).first()
    if rule:
        rule.category = category
        rule.created_from_correction = True
    else:
        rule = Rule(
            merchant_pattern=pattern, category=category, created_from_correction=True
        )
        session.add(rule)
    session.flush()
    return rule
