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
# What must be visible on screen before one of the big apps is believed. Models
# tend to answer with a familiar app even when the screen shows another name.
_EVIDENCE = {
    "gpay": ("gpay", "google"),
    "phonepe": ("phonepe",),
    "paytm": ("paytm",),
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


def shown_on_screen(app: str, brands: Optional[str]) -> bool:
    """Whether the brand names read from the screen support this normalized app name.

    Only the big apps are checked: they are the ones a model falls back to.
    """
    if app not in _EVIDENCE:
        return True
    seen = "".join((brands or "").lower().split())
    return any(word in seen for word in _EVIDENCE[app])


def only_brand(brands: Optional[str]) -> Optional[str]:
    """The normalized brand name if exactly one is on the screen, else None."""
    names = {n.lower(): n for n in map(normalize_app, (brands or "").split(";")) if n}
    return next(iter(names.values())) if len(names) == 1 else None


def same_app(a: str, b: str) -> bool:
    return a.lower() == b.lower()
