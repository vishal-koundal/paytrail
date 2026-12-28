"""Names of the payment apps a screenshot can come from.

The big UPI apps get a short fixed name. Any other app, such as a bank's own
app, keeps the name shown on screen. An unidentified app is None, never a guess.
"""
from __future__ import annotations

from typing import Optional

_ALIASES = {
    "gpay": "gpay",
    "g pay": "gpay",
    "google pay": "gpay",
    "googlepay": "gpay",
    "phonepe": "phonepe",
    "phone pe": "phonepe",
    "paytm": "paytm",
}
_UNKNOWN = {"", "other", "unknown", "none", "null", "n/a"}
MAX_LENGTH = 50


def normalize_app(name: Optional[str]) -> Optional[str]:
    # Commas separate apps in Transaction.seen_in, so a name cannot contain one.
    clean = " ".join((name or "").replace(",", " ").split())[:MAX_LENGTH].strip()
    key = clean.lower()
    if key in _UNKNOWN:
        return None
    return _ALIASES.get(key, clean)


def same_app(a: str, b: str) -> bool:
    return a.lower() == b.lower()
