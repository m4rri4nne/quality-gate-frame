from datetime import UTC, datetime

import pytest

from tqf.analyzers.delivery import add_dora, delivery_metrics
from tqf.core.models import Metric


def run(conclusion: str, hour: int) -> dict[str, object]:
    return {
        "conclusion": conclusion,
        "created_at": f"2026-12-01T{hour:02}:00:00Z",
        "updated_at": f"2026-12-01T{hour:02}:30:00Z",
        "head_commit": {"timestamp": f"2026-12-01T{hour:02}:00:00Z"},
    }


def test_delivery_metrics() -> None:
    runs = [run("success", 5), run("failure", 3), run("failure", 2), run("success", 1)]
    metrics = delivery_metrics(runs, datetime(2026, 12, 2, tzinfo=UTC))
    assert {m.name: m.value for m in metrics} == {
        "deployment_frequency": 0.5,
        "change_failure_rate": 50,
        "lead_time_for_changes": 0.5,
        "time_to_restore": 3,  # from the first failure, 02:30 -> 05:30
    }
    assert delivery_metrics([], datetime(2026, 12, 2, tzinfo=UTC)) == []


def test_missing_environment_is_a_note(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    metrics: list[Metric] = []
    notes: list[str] = []
    add_dora(metrics, notes)
    assert metrics == []
    assert notes[0].startswith("DORA metrics unavailable")
