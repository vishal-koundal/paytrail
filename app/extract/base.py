"""Extractor interface. Implementations are swappable and mockable."""
from __future__ import annotations

from typing import Protocol

from ..schemas import ExtractedTransaction


class ExtractionError(Exception):
    """Extraction failed in a way the caller should record and surface.

    `retryable` tells the pipeline whether to mark the upload as pending
    (transient: API down, rate limit) or failed (bad output, bad image).
    """

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class Extractor(Protocol):
    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        """Return structured, untrusted data for one payment screenshot."""
        ...
