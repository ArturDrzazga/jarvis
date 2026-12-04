"""Tests for the jarvis.tools module (Jarvis's MCP tools; no real agent sessions)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from jarvis import cli, obsidian, tools
from jarvis.research import ResearchResult, Source
from jarvis.tasks import create_task

RESULT = ResearchResult(
    query="AI",
    answer="Krótka odpowiedź.",
    key_facts=("Fakt 1", "Fakt 2", "Fakt 3"),
    sources=(Source("Źródło", "https://example.com"),),
    confidence="wysoki",
    full_report="## Kontekst\nTreść",
)


@pytest.fixture(autouse=True)
def _work_in_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run in a temporary directory, without the real Obsidian vault."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)


def _call(sdk_tool: Any, args: dict[str, Any]) -> tuple[str, bool]:
    """Run a tool handler and return its text and error flag."""
    result = asyncio.run(sdk_tool.handler(args))
    return result["content"][0]["text"], bool(result.get("is_error"))


class FakeFriday:
    """Records Friday runs and the write-mode question."""

    def __init__(self, answer: bool = True, report: str = "Raport", path: str | None = "vault/r.md") -> None:
        self.answer = answer
        self.report = report
        self.path = path
        self.asked: list[str] = []
        self.runs: list[tuple[str, bool]] = []

    def ask(self, title: str) -> bool:
        self.asked.append(title)
        return self.answer

    def run(self, title: str, allow_write: bool) -> tuple[str, str | None]:
        self.runs.append((title, allow_write))
        return self.report, self.path


@pytest.fixture
def friday(monkeypatch: pytest.MonkeyPatch) -> FakeFriday:
    """Replace Friday's question and run in jarvis.cli; create one task."""
    fake = FakeFriday()
    monkeypatch.setattr(cli, "ask_friday_write", fake.ask)
    monkeypatch.setattr(cli, "friday_on_task", fake.run)
    create_task("Zadanie", "Treść", folder=cli.TASKS_FOLDER)
    return fake


# --- draft_task ---------------------------------------------------------------------


def test_draft_task_rejects_empty_description() -> None:
    assert _call(tools.draft_task, {"description": "  "}) == ("Opis zadania jest pusty.", True)


def test_draft_task_reports_saved_title(monkeypatch: pytest.MonkeyPatch) -> None:
    descriptions: list[str] = []
    monkeypatch.setattr(cli, "draft_and_save", lambda text: descriptions.append(text) or "Nowe zadanie")
    text, is_error = _call(tools.draft_task, {"description": " Dodaj test "})
    assert descriptions == ["Dodaj test"]
    assert not is_error
    assert "„Nowe zadanie”" in text
    assert "Nie uruchamiaj go bez prośby użytkownika" in text


def test_draft_task_reports_not_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "draft_and_save", lambda text: None)
    text, is_error = _call(tools.draft_task, {"description": "Dodaj test"})
    assert not is_error
    assert text.startswith("Zadanie nie zostało zapisane")


# --- run_friday ---------------------------------------------------------------------


def test_run_friday_unknown_task_lists_available(friday: FakeFriday) -> None:
    text, is_error = _call(tools.run_friday, {"task_title": "Brak"})
    assert is_error
    assert "Nie ma zadania „Brak”" in text
    assert "Zadanie" in text
    assert friday.runs == []


def test_run_friday_without_write_does_not_ask(friday: FakeFriday) -> None:
    text, is_error = _call(tools.run_friday, {"task_title": "Zadanie"})
    assert not is_error
    assert friday.asked == []
    assert friday.runs == [("Zadanie", False)]
    assert text == "Raport Fridaya (tylko odczyt):\n\nRaport"


def test_run_friday_write_refused_stays_read_only(friday: FakeFriday) -> None:
    friday.answer = False
    text, _ = _call(tools.run_friday, {"task_title": "Zadanie", "write": True})
    assert friday.asked == ["Zadanie"]
    assert friday.runs == [("Zadanie", False)]
    assert "(tylko odczyt)" in text


def test_run_friday_write_approved(friday: FakeFriday) -> None:
    text, _ = _call(tools.run_friday, {"task_title": "Zadanie", "write": True})
    assert friday.runs == [("Zadanie", True)]
    assert "(tryb zapisu)" in text


def test_run_friday_failure_is_an_error_result(
    friday: FakeFriday, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(title: str, allow_write: bool) -> tuple[str, str | None]:
        raise RuntimeError("session failed")

    monkeypatch.setattr(cli, "friday_on_task", failing)
    assert _call(tools.run_friday, {"task_title": "Zadanie"}) == (
        "Friday zakończył pracę błędem: session failed",
        True,
    )


# --- shorten_report -----------------------------------------------------------------


def test_short_report_is_unchanged() -> None:
    assert tools.shorten_report("krótki", None) == "krótki"


def test_long_report_is_cut_with_path(capsys: pytest.CaptureFixture[str]) -> None:
    report = "x" * (tools.MAX_REPORT_CHARS + 500)
    text = tools.shorten_report(report, "vault/r.md")
    assert text.startswith("x" * tools.MAX_REPORT_CHARS + "\n\n[")
    assert text.endswith("[… przycięto 500 znaków; pełny raport: vault/r.md]")
    assert capsys.readouterr().out == ""


def test_long_report_without_path_is_printed_in_full(capsys: pytest.CaptureFixture[str]) -> None:
    report = "y" * (tools.MAX_REPORT_CHARS + 1)
    text = tools.shorten_report(report, None)
    assert text.endswith("[… przycięto 1 znaków; pełny raport wypisany w terminalu]")
    assert report in capsys.readouterr().out


# --- run_research -------------------------------------------------------------------


def test_run_research_returns_digest_and_path(monkeypatch: pytest.MonkeyPatch) -> None:
    queries: list[str] = []
    monkeypatch.setattr(cli, "research_and_save", lambda query: queries.append(query) or (RESULT, "vault/x.md"))
    text, is_error = _call(tools.run_research, {"query": " AI "})
    assert queries == ["AI"]
    assert not is_error
    assert text == f"{RESULT.digest()}\n\nPełny raport: vault/x.md"


def test_run_research_without_vault(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "research_and_save", lambda query: (RESULT, None))
    text, _ = _call(tools.run_research, {"query": "AI"})
    assert text.endswith("Pełny raport: niezapisany w Obsidianie")


def test_run_research_rejects_empty_query() -> None:
    assert _call(tools.run_research, {"query": ""}) == ("Zapytanie jest puste.", True)


def test_run_research_failure_is_an_error_result(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(query: str) -> tuple[ResearchResult, str | None]:
        raise RuntimeError("no network")

    monkeypatch.setattr(cli, "research_and_save", failing)
    assert _call(tools.run_research, {"query": "AI"}) == ("Research zakończył się błędem: no network", True)


# --- server -------------------------------------------------------------------------


def test_create_server_registers_jarvis_tools() -> None:
    server = tools.create_server()
    assert server["type"] == "sdk"
    assert server["name"] == "jarvis"
    assert tools.QUALIFIED_TOOL_NAMES == (
        "mcp__jarvis__draft_task",
        "mcp__jarvis__run_friday",
        "mcp__jarvis__run_research",
    )


# --- queue --------------------------------------------------------------------------


def test_tools_run_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time

    running = 0
    overlap: list[int] = []
    guard = threading.Lock()

    def slow_research(query: str) -> tuple[ResearchResult, str | None]:
        nonlocal running
        with guard:
            running += 1
            overlap.append(running)
        time.sleep(0.05)
        with guard:
            running -= 1
        return RESULT, None

    monkeypatch.setattr(cli, "research_and_save", slow_research)

    async def both() -> None:
        await asyncio.gather(
            tools.run_research.handler({"query": "A"}),
            tools.run_research.handler({"query": "B"}),
        )

    asyncio.run(both())
    assert overlap == [1, 1]
