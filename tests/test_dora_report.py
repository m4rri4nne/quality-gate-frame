import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent / "scripts"))

from dora_report import delivery_metrics  # noqa: E402


def run(conclusion: str, hour: int) -> dict[str, object]:
    return {
        "conclusion": conclusion,
        "created_at": f"2026-12-01T{hour:02}:00:00Z",
        "updated_at": f"2026-12-01T{hour:02}:30:00Z",
        "head_commit": {"timestamp": f"2026-12-01T{hour:02}:00:00Z"},
    }


def test_delivery_metrics() -> None:
    runs = [run("success", 5), run("failure", 3), run("failure", 2), run("success", 1)]
    text = "\n".join(delivery_metrics(runs, datetime(2026, 12, 2, tzinfo=UTC)))
    assert "(2 successful pushes)" in text
    assert "| Lead time for changes | 30.0 min |" in text
    assert "| Change failure rate | 50% (2 of 4) |" in text
    assert "| Time to restore | 3.0 h |" in text  # from the first failure, 02:30 -> 05:30


def test_delivery_metrics_without_runs() -> None:
    text = "\n".join(delivery_metrics([], datetime(2026, 12, 2, tzinfo=UTC)))
    assert "No finished pipeline runs" in text
