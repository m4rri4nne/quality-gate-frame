"""The contract every dynamic analyzer implements."""

from __future__ import annotations

from typing import Protocol

from tqf.core.context import RunContext
from tqf.core.models import AnalysisResult


class Analyzer(Protocol):
    name: str

    def run(self, ctx: RunContext) -> AnalysisResult: ...
