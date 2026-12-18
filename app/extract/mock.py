"""Deterministic extractor for tests and offline demos."""
from __future__ import annotations

from typing import Callable, Union

from ..schemas import ExtractedTransaction
from .base import ExtractionError

Result = Union[ExtractedTransaction, ExtractionError]


class MockExtractor:
    """Returns canned results keyed by filename (or a default)."""

    def __init__(
        self,
        results: dict[str, Result] | None = None,
        default: Result | None = None,
        on_call: Callable[[str], None] | None = None,
    ):
        self.results = results or {}
        self.default = default
        self.calls: list[str] = []
        self.on_call = on_call

    def extract(self, image_bytes: bytes, filename: str) -> ExtractedTransaction:
        self.calls.append(filename)
        if self.on_call:
            self.on_call(filename)
        result = self.results.get(filename, self.default)
        if result is None:
            raise ExtractionError(f"no mock result for {filename}")
        if isinstance(result, ExtractionError):
            raise result
        return result
