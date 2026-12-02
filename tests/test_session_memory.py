"""Tests for the jarvis.session_memory module (temporary directories, no real agent)."""

from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ResultMessage

from jarvis import agent, session_memory
from jarvis.session_memory import SessionMemory, summarize_with_agent

SUMMARY = {
    "agreed": ["Research zapisujemy w Obsidianie"],
    "done": ["Utworzono zadanie"],
    "open_questions": [],
    "next_steps": ["Agent mailowy"],
}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Work in a temporary directory without API credentials."""
    monkeypatch.chdir(tmp_path)
    for name in agent.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def _clock(*times: str) -> Any:
    """Return a clock function yielding the given HH:MM times on 2026-12-02, then the last one."""
    moments: Iterator[datetime] = iter(datetime(2026, 12, 2, *map(int, t.split(":"))) for t in times)
    last: list[datetime] = []

    def now() -> datetime:
        try:
            last[:] = [next(moments)]
        except StopIteration:
            pass
        return last[0]

    return now


def _session(summarizer: Any = None, clock: Any = None, folder: str = "notes") -> SessionMemory:
    """Create a session started at 14:30 with a fake summarizer by default."""
    return SessionMemory(
        folder=folder,
        now=clock or _clock("14:30", "14:31", "14:32", "14:33", "14:40"),
        summarizer=summarizer or (lambda _log: SUMMARY),
    )


def test_session_without_entries_leaves_no_file() -> None:
    session = _session()
    assert session.write_summary() is None
    assert session.path is None
    assert not Path("notes").exists()


def test_first_entry_creates_file_with_header() -> None:
    session = _session()
    session.log("zadanie", "Utworzono zadanie „setup”")
    assert session.path == Path("notes") / "session-2026-12-02-1430.md"
    assert session.path.read_text(encoding="utf-8") == (
        "# Sesja Jarvisa — 2026-12-02 14:30\n\n"
        "Rozpoczęcie: 2026-12-02 14:30\n\n"
        "## Przebieg\n\n"
        "- 14:31 [zadanie] Utworzono zadanie „setup”\n"
    )


def test_entries_are_appended_in_order_on_one_line() -> None:
    session = _session()
    session.log("zadanie", "pierwsze")
    session.log("decyzja", "drugie\n  w dwóch liniach")
    text = session.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert "- 14:31 [zadanie] pierwsze\n- 14:32 [decyzja] drugie w dwóch liniach\n" in text


def test_entry_details_are_indented_under_the_entry() -> None:
    session = _session()
    session.log("research", "„AI”", details="**Odpowiedź:** tak\n\n- fakt")
    text = session.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert "- 14:31 [research] „AI”\n\n  **Odpowiedź:** tak\n\n  - fakt\n" in text


def test_existing_session_file_is_not_overwritten() -> None:
    Path("notes").mkdir()
    existing = Path("notes") / "session-2026-12-02-1430.md"
    existing.write_text("old", encoding="utf-8")
    session = _session()
    session.log("zadanie", "nowe")
    assert session.path == Path("notes") / "session-2026-12-02-1430 (2).md"
    assert existing.read_text(encoding="utf-8") == "old"


def test_write_summary_adds_four_sections_and_keeps_entries() -> None:
    logs: list[str] = []
    session = _session(summarizer=lambda log: logs.append(log) or SUMMARY)
    session.log("zadanie", "Utworzono zadanie")
    path = session.write_summary()
    text = path.read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert "- 14:31 [zadanie] Utworzono zadanie" in text
    assert logs == ["- 14:31 [zadanie] Utworzono zadanie"]
    assert "## Podsumowanie sesji\n\nAktualizacja: 2026-12-02 14:32" in text
    assert "### Co ustaliliśmy\n\n- Research zapisujemy w Obsidianie" in text
    assert "### Co zrobiliśmy\n\n- Utworzono zadanie" in text
    assert "### Otwarte pytania\n\n- (brak)" in text
    assert "### Następne kroki\n\n- Agent mailowy" in text


def test_summary_is_replaced_and_new_entries_go_above_it() -> None:
    session = _session()
    session.log("zadanie", "przed")
    session.write_summary()
    session.log("research", "po")
    session.write_summary()
    text = session.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert text.count("## Podsumowanie sesji") == 1
    assert text.index("[research] po") < text.index("## Podsumowanie sesji")
    assert text.index("[zadanie] przed") < text.index("[research] po")


def test_summary_is_not_rebuilt_without_new_entries() -> None:
    calls: list[str] = []
    session = _session(summarizer=lambda log: calls.append(log) or SUMMARY)
    session.log("zadanie", "x")
    session.write_summary()
    session.write_summary()
    assert len(calls) == 1


def test_failed_summarizer_falls_back_to_entry_list() -> None:
    def failing(_log: str) -> dict[str, list[str]]:
        raise RuntimeError("no agent")

    session = _session(summarizer=failing)
    session.log("decyzja", "Zapisać zadanie „A”: tak")
    session.log("zadanie", "Utworzono zadanie „A”")
    text = session.write_summary().read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert "(podsumowanie z listy wpisów" in text
    assert "### Co ustaliliśmy\n\n- Zapisać zadanie „A”: tak" in text
    assert "### Co zrobiliśmy\n\n- [zadanie] Utworzono zadanie „A”" in text
    assert "### Otwarte pytania\n\n- (brak)" in text


def test_write_error_is_a_warning_not_a_crash(capsys: pytest.CaptureFixture[str]) -> None:
    Path("blocked").write_text("not a directory", encoding="utf-8")
    session = _session(folder="blocked")
    session.log("zadanie", "x")
    assert "Warning: could not write session note" in capsys.readouterr().out
    assert session.path is None
    assert session.write_summary() is None


# --- summarize_with_agent -------------------------------------------------------


def _mock_query(monkeypatch: pytest.MonkeyPatch, data: Any) -> list[dict[str, Any]]:
    """Replace the SDK query() with a fake returning structured output."""
    calls: list[dict[str, Any]] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        calls.append({"prompt": prompt, "options": options})
        yield ResultMessage(
            subtype="success", duration_ms=1, duration_api_ms=1, is_error=False,
            num_turns=1, session_id="s", structured_output=data,
        )

    monkeypatch.setattr(agent, "query", fake_query)
    return calls


def test_summarize_with_agent_uses_no_tools_and_returns_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_query(monkeypatch, {**SUMMARY, "done": ["  Utworzono\n zadanie ", ""]})
    summary = summarize_with_agent("- 14:31 [zadanie] x")
    assert summary["done"] == ["Utworzono zadanie"]
    assert summary["agreed"] == SUMMARY["agreed"]
    options = calls[0]["options"]
    assert options.tools == []
    assert options.setting_sources == []
    assert options.output_format == {
        "type": "json_schema",
        "schema": session_memory.SUMMARY_SCHEMA,
    }
    assert "- 14:31 [zadanie] x" in calls[0]["prompt"]


@pytest.mark.parametrize("data", [None, "text", {"agreed": []}, {**SUMMARY, "done": "x"}])
def test_summarize_with_agent_rejects_invalid_json(
    monkeypatch: pytest.MonkeyPatch, data: Any
) -> None:
    _mock_query(monkeypatch, data)
    with pytest.raises(RuntimeError):
        summarize_with_agent("log")


def test_summarize_with_agent_rejects_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_query(monkeypatch, SUMMARY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        summarize_with_agent("log")
    assert calls == []
