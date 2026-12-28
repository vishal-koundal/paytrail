"""Shared model-walking logic for providers whose free models are shared and flaky.

A provider gives an ordered list of models and a function that tries one model.
A transient failure (`Skip`) moves on to the next model; after a full failed pass
we wait briefly and walk the list again. Anything else, including an
ExtractionError raised by the attempt, stops immediately (for example a bad key).
"""
from __future__ import annotations

import time
from typing import Callable, Sequence, TypeVar

from .base import ExtractionError

T = TypeVar("T")


class Skip(Exception):
    """This model failed for now; try the next one."""

    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def run_with_fallback(
    models: Sequence[str],
    attempt: Callable[[str], T],
    *,
    provider: str,
    rounds: int = 2,
    backoff: float = 3.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    failures: list[str] = []
    any_retryable = False
    for round_no in range(max(1, rounds)):
        if round_no:
            sleep(backoff * round_no)
        for model in models:
            try:
                return attempt(model)
            except Skip as skip:
                failures.append(f"{model}: {skip}")
                any_retryable = any_retryable or skip.retryable

    raise ExtractionError(
        f"{provider} failed on every model (" + "; ".join(failures[-len(models):]) + ")",
        retryable=any_retryable,
    )
