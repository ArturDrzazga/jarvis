"""Tests for the jarvis.research module and the CLI research option (no real web sessions)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ResultMessage

from jarvis import agent, obsidian, research
from jarvis.cli import run
from jarvis.research import ResearchResult, Source, run_research
from jarvis.session_memory import SessionMemory

QUERY = "Najnowsze wiadomości o AI"
FULL_REPORT = (
    "Krótki wstęp.\n\n"
    "## Kontekst\n\nTło tematu.\n\n"
    "## Szczegóły\n\nDużo szczegółów.\n\n### Podsekcja\n\nWięcej.\n\n"
    "## Źródła\n\n- https://example.com/ai"
)
AGENT_JSON: dict[str, Any] = {
    "answer": "AI rozwija się szybko.",
    "key_facts": ["Fakt 1", "Fakt 2", "Fakt 3"],
    "sources": [{"title": "Example", "url": "https://example.com/ai"}],
    "confidence": "średni",
    "full_report": FULL_REPORT,
}
RESULT = ResearchResult(
    query=QUERY,
    answer="AI rozwija się szybko.",
    key_facts=("Fakt 1", "Fakt 2", "Fakt 3"),
    sources=(Source("Example", "https://example.com/ai"),),
    confidence="średni",
    full_report=FULL_REPORT,
)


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


def _result_message(data: Any, is_error: bool = False) -> ResultMessage:
    """Build a ResultMessage carrying structured output."""
    return ResultMessage(
        subtype="error_during_execution" if is_error else "success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id="test-session",
        structured_output=data,
    )


def _mock_query(monkeypatch: pytest.MonkeyPatch, message: ResultMessage) -> list[dict[str, Any]]:
    """Replace the SDK query() with a fake yielding one result; record its arguments."""
    calls: list[dict[str, Any]] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        calls.append({"prompt": prompt, "options": options})
        yield message

    monkeypatch.setattr(agent, "query", fake_query)
    return calls


def _mock_run_research(
    monkeypatch: pytest.MonkeyPatch, result: ResearchResult = RESULT
) -> list[str]:
    """Replace research.run_research with a fake and return the received queries."""
    calls: list[str] = []

    def fake_run_research(query: str) -> ResearchResult:
        calls.append(query)
        return result

    monkeypatch.setattr("jarvis.research.run_research", fake_run_research)
    return calls


# --- run_research -----------------------------------------------------------


def test_run_research_returns_digest_parts_and_full_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_query(monkeypatch, _result_message(AGENT_JSON))
    assert run_research(f"  {QUERY}  ") == RESULT
    assert QUERY in calls[0]["prompt"]


def test_run_research_uses_only_web_tools_and_json(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, _result_message(AGENT_JSON))
    run_research(QUERY)
    options = calls[0]["options"]
    assert options.tools == ["WebSearch", "WebFetch"]
    assert options.allowed_tools == ["WebSearch", "WebFetch"]
    assert options.setting_sources == []
    assert options.system_prompt == research.RESEARCH_SYSTEM_PROMPT
    assert options.output_format == {"type": "json_schema", "schema": research.RESEARCH_SCHEMA}
    for tool in ("Read", "Write", "Edit", "Bash", "Glob", "Grep"):
        assert tool not in options.tools


@pytest.mark.parametrize("query", ["", "   "])
def test_run_research_rejects_empty_query(monkeypatch: pytest.MonkeyPatch, query: str) -> None:
    calls = _mock_query(monkeypatch, _result_message(AGENT_JSON))
    with pytest.raises(ValueError, match="empty"):
        run_research(query)
    assert calls == []


def test_run_research_rejects_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, _result_message(AGENT_JSON))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        run_research(QUERY)
    assert calls == []


def test_run_research_session_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_query(monkeypatch, _result_message(None, is_error=True))
    with pytest.raises(RuntimeError, match="finished with an error"):
        run_research(QUERY)


@pytest.mark.parametrize("data", [
    None,
    "text",
    {**AGENT_JSON, "answer": "  "},
    {**AGENT_JSON, "key_facts": []},
    {**AGENT_JSON, "key_facts": "not a list"},
    {**AGENT_JSON, "full_report": ""},
])
def test_run_research_rejects_incomplete_result(monkeypatch: pytest.MonkeyPatch, data: Any) -> None:
    _mock_query(monkeypatch, _result_message(data))
    with pytest.raises(RuntimeError, match="without a result|incomplete"):
        run_research(QUERY)


def test_run_research_cleans_facts_sources_and_confidence(monkeypatch: pytest.MonkeyPatch) -> None:
    data = {
        **AGENT_JSON,
        "key_facts": [f"F{i}" for i in range(10)] + ["  "],
        "sources": [{"title": "", "url": "https://a.example"}, {"title": "No URL", "url": ""}, "bad"],
        "confidence": "pewny",
    }
    _mock_query(monkeypatch, _result_message(data))
    result = run_research(QUERY)
    assert result.key_facts == tuple(f"F{i}" for i in range(7))
    assert result.sources == (Source("https://a.example", "https://a.example"),)
    assert result.confidence == "nieznany"


# --- ResearchResult -------------------------------------------------------------


def test_digest_contains_answer_facts_sources_and_confidence() -> None:
    digest = RESULT.digest()
    assert "**Odpowiedź:** AI rozwija się szybko." in digest
    assert "- Fakt 1\n- Fakt 2\n- Fakt 3" in digest
    assert "- Example — https://example.com/ai" in digest
    assert "**Pewność:** średni" in digest
    assert "Dużo szczegółów." not in digest


def test_sections_split_report_at_level_two_headings() -> None:
    sections = RESULT.sections()
    assert [title for title, _ in sections] == ["Wstęp", "Kontekst", "Szczegóły", "Źródła"]
    assert sections[2][1] == "Dużo szczegółów.\n\n### Podsekcja\n\nWięcej."


def test_sections_report_without_headings_is_one_section() -> None:
    result = ResearchResult(QUERY, "a", ("f",), (), "niski", "Tylko tekst.")
    assert result.sections() == [("Pełny raport", "Tylko tekst.")]


def test_obsidian_note_has_query_digest_and_full_report() -> None:
    note = RESULT.obsidian_note()
    assert note.startswith(f"# {QUERY}\n\n**Odpowiedź:**")
    assert FULL_REPORT in note


# --- CLI option 8 -----------------------------------------------------------


def test_research_option_shows_digest_and_saves_full_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_run_research(monkeypatch)
    saved: list[tuple[str, str]] = []

    def fake_save_research_report(topic: str, report: str) -> str:
        saved.append((topic, report))
        return "vault/Jarvis/Research/report.md"

    monkeypatch.setattr("jarvis.obsidian.save_research_report", fake_save_research_report)
    _feed_input(monkeypatch, "8", QUERY, "", "10")
    run()
    output = capsys.readouterr().out
    assert queries == [QUERY]
    assert saved == [(QUERY, RESULT.obsidian_note())]
    assert "AI rozwija się szybko." in output
    assert "Dużo szczegółów." not in output
    assert "Report saved to Obsidian: vault/Jarvis/Research/report.md" in output


def test_research_option_expand_shows_chosen_section_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", QUERY, "rozwiń", "3", "rozwin", "2", "", "10")
    run()
    output = capsys.readouterr().out
    assert "1. Wstęp\n2. Kontekst\n3. Szczegóły\n4. Źródła" in output
    assert "## Szczegóły\n\nDużo szczegółów." in output
    assert "## Kontekst\n\nTło tematu." in output
    assert "Krótki wstęp." not in output


def test_research_option_invalid_section_number(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", QUERY, "rozwiń", "9", "", "10")
    run()
    assert "Invalid section number" in capsys.readouterr().out


def test_research_option_writes_file_to_vault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "Co nowego w AI?", "", "10")
    run()
    reports = list((vault / "Jarvis" / "Research").glob("Research - Co nowego w AI *.md"))
    assert len(reports) == 1
    assert reports[0].read_text(encoding="utf-8") == RESULT.obsidian_note()
    assert not (vault / "Jarvis" / "Friday").exists()


def test_research_option_empty_query(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "   ", "10")
    run()
    assert queries == []
    assert "Error: research query is empty" in capsys.readouterr().out


def test_research_option_handles_research_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_run_research(query: str) -> ResearchResult:
        raise RuntimeError("web search unavailable")

    monkeypatch.setattr("jarvis.research.run_research", failing_run_research)
    _feed_input(monkeypatch, "8", QUERY, "10")
    run()
    assert "Error: research failed (web search unavailable)" in capsys.readouterr().out


def test_research_option_vault_not_set_still_allows_expand(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", QUERY, "rozwiń", "3", "", "10")
    run()
    output = capsys.readouterr().out
    assert "AI rozwija się szybko." in output
    assert "Error: OBSIDIAN_VAULT_PATH is not set; report not saved" in output
    assert "Dużo szczegółów." in output


def test_research_option_handles_save_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)

    def failing_save(topic: str, report: str) -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("jarvis.obsidian.save_research_report", failing_save)
    _feed_input(monkeypatch, "8", QUERY, "", "10")
    run()
    output = capsys.readouterr().out
    assert "AI rozwija się szybko." in output
    assert "Error: could not save report to Obsidian (access denied)" in output


def test_research_option_unusable_file_name_keeps_digest(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_run_research(monkeypatch)
    _feed_input(monkeypatch, "8", "???", "", "10")
    run()
    output = capsys.readouterr().out
    assert "AI rozwija się szybko." in output
    assert "Error: the query cannot be used as a file name; report not saved" in output


def test_research_option_logs_digest_to_session(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_run_research(monkeypatch)
    session = SessionMemory(folder=Path("vault") / "Jarvis" / "Dziennik", summarizer=lambda _log: {})
    _feed_input(monkeypatch, "8", QUERY, "rozwiń", "2", "", "10")
    run(session)
    assert session.path is not None
    text = session.path.read_text(encoding="utf-8")
    assert f"[research] „{QUERY}” — pełny raport: niezapisany (tylko w tej sesji)" in text
    assert "  **Odpowiedź:** AI rozwija się szybko." in text
    assert "Tło tematu." not in text
    assert f"[research] Rozwinięto sekcję „Kontekst” raportu „{QUERY}”" in text
