"""Tests for the jarvis.session_memory module (temporary directories, no real agent)."""

from collections.abc import AsyncIterator, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ResultMessage

from jarvis import agent, obsidian, session_memory
from jarvis.session_memory import SessionMemory, mechanical_summary, summarize_with_agent

SUMMARY = {
    "agreed": ["Research zapisujemy w Obsidianie"],
    "done": ["Utworzono zadanie"],
    "open_questions": [],
    "next_steps": ["Agent mailowy"],
}
DIARY = Path("vault") / "Jarvis" / "Dziennik"
NOTE = DIARY / "2026-12-02.md"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Work in a temporary directory without API credentials."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)
    for name in agent.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def _clock(*moments: str) -> Callable[[], datetime]:
    """Return a clock yielding the given times ("HH:MM" on 2026-12-02, or "YYYY-MM-DD HH:MM").

    After the last value the clock keeps returning it.
    """
    values = [
        datetime.fromisoformat(m if " " in m else f"2026-12-02 {m}") for m in moments
    ]

    def now() -> datetime:
        return values.pop(0) if len(values) > 1 else values[0]

    return now


def _session(
    *moments: str, summarizer: Any = None, folder: Path | str = DIARY
) -> SessionMemory:
    """Create a session with a fake clock and summarizer."""
    return SessionMemory(
        folder=folder,
        now=_clock(*(moments or ("14:31", "14:32", "14:33", "14:34", "14:40"))),
        summarizer=summarizer or (lambda _log: SUMMARY),
    )


def _text(path: Path = NOTE) -> str:
    """Read a note."""
    return path.read_text(encoding="utf-8")


# --- daily note -------------------------------------------------------------------


def test_run_without_entries_leaves_no_file() -> None:
    session = _session()
    assert session.write_day_summary() is None
    assert session.path is None
    assert not DIARY.exists()


def test_first_entry_creates_daily_note_with_header() -> None:
    session = _session()
    session.log("zadanie", "Utworzono zadanie „setup”")
    assert session.path == NOTE
    assert _text() == (
        "# Dziennik — 2026-12-02\n\n"
        "## Przebieg\n\n"
        "- [14:31] [zadanie] Utworzono zadanie „setup”\n"
    )


def test_entries_are_appended_in_order_on_one_line() -> None:
    session = _session()
    session.log("zadanie", "pierwsze")
    session.log("decyzja", "drugie\n  w dwóch liniach")
    assert "- [14:31] [zadanie] pierwsze\n- [14:32] [decyzja] drugie w dwóch liniach\n" in _text()


def test_entry_details_are_indented_under_the_entry() -> None:
    session = _session()
    session.log("research", "„AI”", details="**Odpowiedź:** tak\n\n- fakt")
    assert "- [14:31] [research] „AI”\n\n  **Odpowiedź:** tak\n\n  - fakt\n" in _text()


def test_second_run_same_day_appends_to_the_same_note() -> None:
    first = _session("09:00", "09:05")
    first.log("zadanie", "rano")
    first.write_day_summary()
    second = _session("15:00", "15:05")
    second.log("research", "po południu")
    assert second.path == NOTE
    text = _text()
    assert text.count("# Dziennik — 2026-12-02") == 1
    assert text.index("[09:00] [zadanie] rano") < text.index("[15:00] [research] po południu")
    assert text.index("[15:00] [research] po południu") < text.index("## Podsumowanie dnia")


def test_entries_after_midnight_go_to_the_next_day() -> None:
    session = _session("23:59", "2026-12-03 00:01")
    session.log("zadanie", "wieczorem")
    session.log("zadanie", "po północy")
    assert "wieczorem" in _text()
    assert "po północy" not in _text()
    next_day = DIARY / "2026-12-03.md"
    assert session.path == next_day
    assert _text(next_day).startswith("# Dziennik — 2026-12-03\n")
    assert "- [00:01] [zadanie] po północy" in _text(next_day)


# --- day summary (/end-day) -------------------------------------------------------


def test_day_summary_adds_four_sections_and_keeps_entries() -> None:
    logs: list[str] = []
    session = _session(summarizer=lambda log: logs.append(log) or SUMMARY)
    session.log("zadanie", "Utworzono zadanie")
    path = session.write_day_summary()
    text = _text(path)  # type: ignore[arg-type]
    assert "- [14:31] [zadanie] Utworzono zadanie" in text
    assert logs == ["- [14:31] [zadanie] Utworzono zadanie"]
    assert "## Podsumowanie dnia\n\nAktualizacja: 2026-12-02 14:33" in text
    assert "### Co ustaliliśmy\n\n- Research zapisujemy w Obsidianie" in text
    assert "### Co zrobiliśmy\n\n- Utworzono zadanie" in text
    assert "### Otwarte pytania\n\n- (brak)" in text
    assert "### Następne kroki\n\n- Agent mailowy" in text


def test_summary_covers_all_runs_of_the_day() -> None:
    first = _session("09:00", "09:05")
    first.log("zadanie", "rano")
    first.write_day_summary()
    logs: list[str] = []
    second = _session("15:00", "15:05", summarizer=lambda log: logs.append(log) or SUMMARY)
    second.log("research", "po południu")
    second.write_day_summary()
    assert logs == ["- [09:00] [zadanie] rano\n- [15:00] [research] po południu"]


def test_summary_is_replaced_not_duplicated() -> None:
    session = _session()
    session.log("zadanie", "przed")
    session.write_day_summary()
    session.log("research", "po")
    session.write_day_summary()
    text = _text()
    assert text.count("## Podsumowanie dnia") == 1
    assert text.index("[zadanie] przed") < text.index("[research] po")
    assert text.index("[research] po") < text.index("## Podsumowanie dnia")


def test_logging_never_writes_a_day_summary() -> None:
    session = _session()
    session.log("zadanie", "a")
    session.log("research", "b")
    assert "## Podsumowanie dnia" not in _text()


def test_entries_logged_by_the_summarizer_are_kept() -> None:
    session: SessionMemory

    def summarizer(log: str) -> dict[str, list[str]]:
        session.log("tokeny", "Podsumowanie dnia — gotowe: wyjście 10 tokenów")
        return SUMMARY

    session = _session(summarizer=summarizer)
    session.log("zadanie", "Utworzono zadanie")
    text = _text(session.write_day_summary())  # type: ignore[arg-type]
    assert "- [14:31] [zadanie] Utworzono zadanie" in text
    assert "[tokeny] Podsumowanie dnia — gotowe: wyjście 10 tokenów" in text
    assert text.index("[tokeny]") < text.index("## Podsumowanie dnia")
    assert text.count("## Podsumowanie dnia") == 1


def test_day_summary_works_in_a_run_without_own_entries() -> None:
    earlier = _session("09:00")
    earlier.log("zadanie", "rano")
    logs: list[str] = []
    closing = _session("18:00", summarizer=lambda log: logs.append(log) or SUMMARY)
    assert closing.entries == []
    assert closing.write_day_summary() == NOTE
    assert logs == ["- [09:00] [zadanie] rano"]
    assert "## Podsumowanie dnia" in _text()


def test_day_summary_without_a_note_writes_nothing() -> None:
    assert _session().write_day_summary() is None
    assert not DIARY.exists()


def test_day_summary_for_a_given_day() -> None:
    session = _session("2026-12-01 10:00", "2026-12-02 09:00")
    session.log("zadanie", "wczoraj")
    session.write_day_summary(datetime(2026, 12, 1).date())
    assert "## Podsumowanie dnia" in _text(DIARY / "2026-12-01.md")


def test_failed_summarizer_falls_back_to_entry_list() -> None:
    def failing(_log: str) -> dict[str, list[str]]:
        raise RuntimeError("no agent")

    session = _session(summarizer=failing)
    session.log("decyzja", "Zapisać zadanie „A”: tak")
    session.log("zadanie", "Utworzono zadanie „A”")
    text = _text(session.write_day_summary())  # type: ignore[arg-type]
    assert "(podsumowanie z listy wpisów" in text
    assert "### Co ustaliliśmy\n\n- Zapisać zadanie „A”: tak" in text
    assert "### Co zrobiliśmy\n\n- [zadanie] Utworzono zadanie „A”" in text
    assert "### Otwarte pytania\n\n- (brak)" in text


def test_mechanical_summary_ignores_detail_lines() -> None:
    log = "- [10:00] [research] „AI”\n\n  - fakt z digestu\n- [10:01] [decyzja] tak"
    assert mechanical_summary(log) == {
        "agreed": ["tak"],
        "done": ["[research] „AI”"],
        "open_questions": [],
        "next_steps": [],
    }


def test_write_error_is_a_warning_not_a_crash(capsys: pytest.CaptureFixture[str]) -> None:
    Path("blocked").write_text("not a directory", encoding="utf-8")
    session = _session(folder="blocked")
    session.log("zadanie", "x")
    assert "Warning: could not write daily note" in capsys.readouterr().out
    assert session.path is None
    assert session.write_day_summary() is None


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
    summary = summarize_with_agent("- [14:31] [zadanie] x")
    assert summary["done"] == ["Utworzono zadanie"]
    assert summary["agreed"] == SUMMARY["agreed"]
    options = calls[0]["options"]
    assert options.tools == []
    assert options.setting_sources == []
    assert options.output_format == {
        "type": "json_schema",
        "schema": session_memory.SUMMARY_SCHEMA,
    }
    assert "- [14:31] [zadanie] x" in calls[0]["prompt"]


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


# --- location in the Obsidian vault -------------------------------------------------


def test_default_folder_is_jarvis_dziennik_in_the_vault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "my-vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    session = SessionMemory(now=_clock("14:31"), summarizer=lambda _log: SUMMARY)
    session.log("zadanie", "x")
    assert session.path == vault / "Jarvis" / "Dziennik" / "2026-12-02.md"
    assert session.write_day_summary() == session.path
    assert "## Podsumowanie dnia" in _text(session.path)


def test_without_vault_the_daily_note_is_disabled(capsys: pytest.CaptureFixture[str]) -> None:
    session = SessionMemory(now=_clock("14:31"), summarizer=lambda _log: SUMMARY)
    assert session.is_enabled() is False
    session.log("zadanie", "a")
    session.log("zadanie", "b")
    output = capsys.readouterr().out
    assert output.count("Daily note disabled: OBSIDIAN_VAULT_PATH is not set; this run is not recorded.") == 1
    assert session.path is None
    assert session.today_note_path() is None
    assert session.write_day_summary() is None
    assert [entry.text for entry in session.entries] == ["a", "b"]
    assert not Path("notes").exists()


def test_vault_path_that_does_not_exist_disables_the_daily_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(tmp_path / "missing"))
    session = SessionMemory(now=_clock("14:31"))
    session.log("zadanie", "x")
    assert "Daily note disabled: Obsidian vault not found" in capsys.readouterr().out
    assert not (tmp_path / "missing").exists()
