"""Tests for the jarvis.research module and the CLI research option (no real web sessions)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ResultMessage

from jarvis import agent, obsidian, research
from jarvis.cli import run
from jarvis.research import run_research

QUERY = "Najnowsze wiadomości o AI"
SUMMARY = "Podsumowanie.\n\nŹródła:\n- https://example.com/ai"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Work in a temporary directory, without the real vault or API credentials."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)
    for name in agent.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def _feed_input(monkeypatch: pytest.MonkeyPatch, *values: str) -> None:
    """Replace input() with a function returning the given values in order."""
    answers = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))


def _result(text: str | None, is_error: bool = False) -> ResultMessage:
    """Build a ResultMessage with the given text."""
    return ResultMessage(
        subtype="error_during_execution" if is_error else "success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id="test-session",
        result=text,
    )


def _mock_query(monkeypatch: pytest.MonkeyPatch, message: ResultMessage) -> list[dict[str, Any]]:
    """Replace the SDK query() with a fake yielding one result; record its arguments."""
    calls: list[dict[str, Any]] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        calls.append({"prompt": prompt, "options": options})
        yield message

    monkeypatch.setattr(agent, "query", fake_query)
    return calls


def _mock_run_research(monkeypatch: pytest.MonkeyPatch, summary: str = SUMMARY) -> list[str]:
    """Replace research.run_research with a fake and return the received queries."""
    calls: list[str] = []

    def fake_run_research(query: str) -> str:
        calls.append(query)
        return summary

    monkeypatch.setattr("jarvis.research.run_research", fake_run_research)
    return calls


# --- run_research -----------------------------------------------------------


def test_run_research_returns_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, _result(SUMMARY))
    assert run_research(f"  {QUERY}  ") == SUMMARY
    assert QUERY in calls[0]["prompt"]


def test_run_research_uses_only_web_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, _result(SUMMARY))
    run_research(QUERY)
    options = calls[0]["options"]
    assert options.tools == ["WebSearch", "WebFetch"]
    assert options.allowed_tools == ["WebSearch", "WebFetch"]
    assert options.setting_sources == []
    assert options.system_prompt == research.RESEARCH_SYSTEM_PROMPT
    for tool in ("Read", "Write", "Edit", "Bash", "Glob", "Grep"):
        assert tool not in options.tools


@pytest.mark.parametrize("query", ["", "   "])
def test_run_research_rejects_empty_query(monkeypatch: pytest.MonkeyPatch, query: str) -> None:
    calls = _mock_query(monkeypatch, _result(SUMMARY))
    with pytest.raises(ValueError, match="empty"):
        run_research(query)
    assert calls == []


def test_run_research_rejects_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, _result(SUMMARY))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        run_research(QUERY)
    assert calls == []


def test_run_research_session_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_query(monkeypatch, _result(None, is_error=True))
    with pytest.raises(RuntimeError, match="finished with an error"):
        run_research(QUERY)


@pytest.mark.parametrize("text", [None, "", "   "])
def test_run_research_empty_summary(monkeypatch: pytest.MonkeyPatch, text: str | None) -> None:
    _mock_query(monkeypatch, _result(text))
    with pytest.raises(RuntimeError, match="without a summary"):
        run_research(QUERY)


# --- CLI option 8 -----------------------------------------------------------


def test_research_option_runs_research_and_saves_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_run_research(monkeypatch)
    saved: list[tuple[str, str]] = []

    def fake_save_research_report(topic: str, report: str) -> str:
        saved.append((topic, report))
        return "vault/Jarvis/Research/report.md"

    monkeypatch.setattr("jarvis.obsidian.save_research_report", fake_save_research_report)
    _feed_input(monkeypatch, "8", QUERY, "9")
    run()
    output = capsys.readouterr().out
    assert queries == [QUERY]
    assert saved == [(QUERY, f"# {QUERY}\n\n{SUMMARY}")]
    assert SUMMARY in output
    assert "Report saved to Obsidian: vault/Jarvis/Research/report.md" in output


def test_research_option_writes_file_to_vault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "Co nowego w AI?", "9")
    run()
    reports = list((vault / "Jarvis" / "Research").glob("Research - Co nowego w AI *.md"))
    assert len(reports) == 1
    assert reports[0].read_text(encoding="utf-8") == f"# Co nowego w AI?\n\n{SUMMARY}"
    assert not (vault / "Jarvis" / "Friday").exists()


def test_research_option_empty_query(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "   ", "9")
    run()
    assert queries == []
    assert "Error: research query is empty" in capsys.readouterr().out


def test_research_option_handles_research_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_run_research(query: str) -> str:
        raise RuntimeError("web search unavailable")

    monkeypatch.setattr("jarvis.research.run_research", failing_run_research)
    _feed_input(monkeypatch, "8", QUERY, "9")
    run()
    assert "Error: research failed (web search unavailable)" in capsys.readouterr().out


def test_research_option_vault_not_set_keeps_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", QUERY, "9")
    run()
    output = capsys.readouterr().out
    assert SUMMARY in output
    assert "Error: OBSIDIAN_VAULT_PATH is not set; report not saved" in output


def test_research_option_handles_save_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)

    def failing_save(topic: str, report: str) -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("jarvis.obsidian.save_research_report", failing_save)
    _feed_input(monkeypatch, "8", QUERY, "9")
    run()
    output = capsys.readouterr().out
    assert SUMMARY in output
    assert "Error: could not save report to Obsidian (access denied)" in output


def test_research_option_unusable_file_name_keeps_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "???", "9")
    run()
    output = capsys.readouterr().out
    assert SUMMARY in output
    assert "Error: the query cannot be used as a file name; report not saved" in output
