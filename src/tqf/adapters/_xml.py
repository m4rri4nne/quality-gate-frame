"""Small helpers shared by the test-result parsers (JUnit, NUnit, xUnit)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_MESSAGE = 500


def file_mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)


def parse_timestamp(value: str | None, fallback: datetime) -> datetime:
    """ISO-ish timestamp -> aware datetime (naive values are taken as UTC)."""
    if value:
        try:
            ts = datetime.fromisoformat(value.strip())
        except ValueError:
            return fallback
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return fallback


def to_float(value: str | None) -> float:
    try:
        return float(value) if value else 0.0
    except ValueError:
        return 0.0


def clean_message(text: str | None) -> str:
    """Collapse whitespace and cap the length of a failure/skip message."""
    return " ".join((text or "").split())[:MAX_MESSAGE]


def child_text(parent: ET.Element | None, tag: str) -> str:
    """Text of `<parent><tag>text</tag></parent>` ('' if absent)."""
    if parent is None:
        return ""
    child = parent.find(tag)
    return clean_message(child.text) if child is not None else ""
