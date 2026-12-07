import threading
from pathlib import Path

import pytest
from rich.console import Console

from tqf.analyzers.agent import Review, Verdict, load_api_key, resolve_readable, review_findings
from tqf.core.engine import Engine
from tqf.core.models import Report
from tqf.reporters import console as console_reporter


def _report(tmp_path: Path) -> Report:
    file = tmp_path / "test_x.py"
    file.write_text("def test_a():\n    pass\n\n\ndef test_b():\n    assert True\n", "utf-8")
    return Engine().analyze([file])


def test_verdicts_are_matched_to_findings(tmp_path: Path) -> None:
    report = _report(tmp_path)
    prompts: list[str] = []

    def ask(prompt: str) -> Review:
        prompts.append(prompt)
        return Review(
            verdicts=[Verdict(number=2, verdict="valid", reason="[bold]r", suggestion="fix [x]")]
        )

    review_findings(report, ask)

    assert "1. TQ001" in prompts[0] and "2. TQ002" in prompts[0]
    assert [r.finding.rule_id for r in report.reviews] == ["TQ002"]
    assert len(report.findings) == 2  # advisory: nothing removed
    assert any("no verdict for 1 finding" in n for n in report.notes)

    console = Console(record=True, width=200)
    console_reporter.render_reviews(report, report.notes, console)
    output = console.export_text()
    assert "[bold]r" in output and "fix [x]" in output  # model text is not parsed as markup


def test_a_failing_agent_keeps_the_report(tmp_path: Path) -> None:
    report = _report(tmp_path)

    def ask(prompt: str) -> Review:
        raise RuntimeError("no credentials")

    review_findings(report, ask)

    assert report.reviews == []
    assert len(report.findings) == 2
    assert "no credentials" in report.notes[-1]


@pytest.mark.parametrize("path", ["../secret.py", ".venv/lib.py", "notes.txt", "missing.py"])
def test_agent_cannot_read_outside_the_sources(tmp_path: Path, path: str) -> None:
    root = tmp_path / "project"
    (root / ".venv").mkdir(parents=True)
    for file in (tmp_path / "secret.py", root / ".venv" / "lib.py", root / "notes.txt"):
        file.write_text("x", "utf-8")

    with pytest.raises(ValueError):
        resolve_readable(root, path)


def test_api_key_comes_from_env_file_unless_exported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("dotenv")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        load_api_key(tmp_path)

    (tmp_path / ".env").write_text("GEMINI_API_KEY=from-file\n", "utf-8")
    assert load_api_key(tmp_path) == "from-file"

    monkeypatch.setenv("GEMINI_API_KEY", "exported")
    assert load_api_key(tmp_path) == "exported"


def test_files_are_reviewed_in_parallel_and_kept_in_order(tmp_path: Path) -> None:
    for name in ("test_a.py", "test_b.py"):
        (tmp_path / name).write_text("def test_x():\n    pass\n", "utf-8")
    report = Engine().analyze([tmp_path])
    both_running = threading.Barrier(2, timeout=5)  # breaks if the calls are sequential

    def ask(prompt: str) -> Review:
        both_running.wait()
        return Review(verdicts=[Verdict(number=1, verdict="valid", reason="r")])

    review_findings(report, ask)

    assert [Path(r.finding.file).name for r in report.reviews] == ["test_a.py", "test_b.py"]
