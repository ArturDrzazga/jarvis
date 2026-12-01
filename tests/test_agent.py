"""Tests for the jarvis.agent module (no real Friday sessions)."""

import inspect
from pathlib import Path

import pytest

from jarvis import agent
from jarvis.agent import run_friday


def test_run_friday_signature() -> None:
    signature = inspect.signature(run_friday)
    assert list(signature.parameters) == ["task_path"]
    assert signature.parameters["task_path"].annotation is str
    assert signature.return_annotation is str


def test_run_friday_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        run_friday(str(tmp_path / "missing.md"))


def test_run_friday_rejects_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    task = tmp_path / "task.md"
    task.write_text("# task", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        run_friday(str(task))


def test_friday_prompt_has_no_frontmatter() -> None:
    prompt = agent._load_friday_prompt()
    assert prompt.startswith("Jesteś Friday")
    assert "name: friday" not in prompt
