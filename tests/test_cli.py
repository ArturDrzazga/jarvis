"""Tests for the jarvis.cli module."""

from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from jarvis import agent as agent_module
from jarvis import events, obsidian
from jarvis.agent import TaskDraft
from jarvis import cli
from jarvis.cli import get_choice, offer_cleanup, run, show_menu
from jarvis.notes import load_note, save_note
from jarvis.permissions import decide
from jarvis.research import ResearchResult, Source
from jarvis.session_memory import SessionMemory
from jarvis.tasks import create_task, list_tasks, load_task


@pytest.fixture(autouse=True)
def _work_in_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run every test in a temporary directory so default folders stay out of the repo.

    Also unset the vault variable so no test can reach the user's real Obsidian vault.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)


def _feed_input(monkeypatch: pytest.MonkeyPatch, *values: str) -> None:
    """Replace input() with a function returning the given values in order."""
    answers = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))


def _mock_run_friday(
    monkeypatch: pytest.MonkeyPatch, report: str = "Mocked report"
) -> list[tuple[str, bool]]:
    """Replace agent.run_friday with a fake and return the recorded (path, allow_write) calls."""
    calls: list[tuple[str, bool]] = []

    def fake_run_friday(
        task_path: str, allow_write: bool = False, approve: Any = None, notify: Any = None
    ) -> str:
        calls.append((task_path, allow_write))
        return report

    monkeypatch.setattr("jarvis.agent.run_friday", fake_run_friday)
    return calls


def test_show_menu_prints_all_options(capsys: pytest.CaptureFixture[str]) -> None:
    show_menu()
    output = capsys.readouterr().out
    for label in ["1. Dodaj notatkę", "2. Pokaż notatki", "3. Dodaj zadanie",
                  "4. Pokaż zadania", "5. Uruchom Fridaya na zadaniu",
                  "6. Utwórz zadanie z opisu", "7. Tryb rozmowy",
                  "8. Research w internecie", "9. Jarvis (beta)", "10. Wyjście"]:
        assert label in output


def test_get_choice_returns_stripped_input(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "  3  ")
    assert get_choice() == "3"


def test_run_invalid_choice_then_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "0", "10")
    run()
    assert "Invalid choice" in capsys.readouterr().out


def test_run_removes_its_event_listener(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "_listeners", [])
    _feed_input(monkeypatch, "10")
    run()
    assert events._listeners == []


def test_log_usage_records_only_finished_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    session = SessionMemory(folder=DIARY, now=lambda: datetime(2026, 12, 2, 9, 0), summarizer=lambda _log: {})
    monkeypatch.setattr(cli, "_session", session)
    cli._log_usage(events.Event(events.AGENT_STARTED, "research", "Research szuka"))
    cli._log_usage(events.Event(events.AGENT_TOOL, "research", "Research: WebSearch AI"))
    cli._log_usage(events.Event(events.AGENT_FAILED, "research", "Research: błąd (x)"))
    cli._log_usage(events.Event(events.AGENT_FINISHED, "research", "Research — gotowe: wyjście 45 tokenów"))
    assert [(entry.kind, entry.text) for entry in session.entries] == [
        ("tokeny", "Research — gotowe: wyjście 45 tokenów")
    ]


class FakeBeta:
    """Records calls to jarvis.beta.run."""

    def __init__(self) -> None:
        self.calls: list[bool] = []

    def run(self, auto_writes: bool, approve: Any, notify: Any, log: Any, end_day: Any) -> None:
        self.calls.append(auto_writes)


@pytest.mark.parametrize(("answer", "expected"), [("t", True), ("n", False)])
def test_jarvis_beta_option_asks_about_auto_writes(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    from jarvis import beta

    for name in agent_module.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    fake = FakeBeta()
    monkeypatch.setattr(beta, "run", fake.run)
    _feed_input(monkeypatch, "9", answer, "10")
    run()
    assert fake.calls == [expected]


def test_jarvis_beta_option_refuses_api_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from jarvis import beta

    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    fake = FakeBeta()
    monkeypatch.setattr(beta, "run", fake.run)
    _feed_input(monkeypatch, "9", "10")
    run()
    assert fake.calls == []
    assert "ANTHROPIC_API_KEY is set" in capsys.readouterr().out


def test_jarvis_beta_option_reports_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from jarvis import beta

    for name in agent_module.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)

    def failing(*args: Any) -> None:
        raise RuntimeError("CLI not found")

    monkeypatch.setattr(beta, "run", failing)
    _feed_input(monkeypatch, "9", "n", "10")
    run()
    assert "Error: Jarvis (beta) failed (CLI not found)" in capsys.readouterr().out


def test_add_note_saves_note(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "Idea", "Zażółć gęślą jaźń", "10")
    run()
    assert load_note("Idea") == "Zażółć gęślą jaźń"
    assert "Note saved:" in capsys.readouterr().out


def test_show_notes_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    save_note("b", "2")
    save_note("a", "1")
    _feed_input(monkeypatch, "2", "10")
    run()
    output = capsys.readouterr().out
    assert "- a\n- b" in output


def test_show_notes_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "2", "10")
    run()
    assert "No notes yet." in capsys.readouterr().out


def test_add_task_creates_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "3", "setup", "Install dependencies", "10")
    run()
    assert load_task("setup") == "# setup\n\nInstall dependencies"
    assert "Task created:" in capsys.readouterr().out


def test_show_tasks_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("deploy", "x")
    _feed_input(monkeypatch, "4", "10")
    run()
    assert "- deploy" in capsys.readouterr().out


def test_show_tasks_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "4", "10")
    run()
    assert "No tasks yet." in capsys.readouterr().out


def test_invalid_title_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "../evil", "x", "10")
    run()
    assert "Error: Invalid note title" in capsys.readouterr().out


def test_file_not_found_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise() -> list[str]:
        raise FileNotFoundError(2, "No such file", "notes")

    monkeypatch.setattr("jarvis.notes.list_notes", _raise)
    _feed_input(monkeypatch, "2", "10")
    run()
    assert "Error: file not found (notes)" in capsys.readouterr().out


def test_run_friday_option_calls_agent_with_task_path(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    create_task("beta", "b")
    calls = _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "5", "2", "n", "10")
    run()
    assert calls == [(str(Path("tasks") / "beta.md"), False)]
    assert "Plan from Friday" in capsys.readouterr().out


def test_run_friday_option_without_tasks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "10")
    run()
    assert calls == []
    assert "No tasks yet." in capsys.readouterr().out


@pytest.mark.parametrize("answer", ["0", "3", "abc", ""])
def test_run_friday_option_invalid_number(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    create_task("alpha", "a")
    create_task("beta", "b")
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", answer, "10")
    run()
    assert calls == []
    assert "Invalid task number" in capsys.readouterr().out


def test_run_friday_option_handles_agent_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")

    def failing_run_friday(
        task_path: str, allow_write: bool = False, approve: Any = None, notify: Any = None
    ) -> str:
        raise RuntimeError("session failed")

    monkeypatch.setattr("jarvis.agent.run_friday", failing_run_friday)
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    assert "Error: Friday failed (session failed)" in capsys.readouterr().out


@pytest.mark.parametrize(("answer", "expected"), [
    ("t", True),
    ("T", True),
    ("tak", True),
    ("y", True),
    ("n", False),
    ("", False),
    ("nie", False),
    ("x", False),
])
def test_run_friday_option_passes_allow_write(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    create_task("alpha", "a")
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "1", answer, "10")
    run()
    assert calls == [(str(Path("tasks") / "alpha.md"), expected)]


def test_run_friday_option_announces_write_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "1", "t", "10")
    run()
    assert "Write mode on: tasks/ and notes/ automatically" in capsys.readouterr().out


def test_run_friday_option_read_only_has_no_write_notice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    assert "Write mode on" not in capsys.readouterr().out


def test_run_friday_option_saves_report_to_obsidian(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    saved: list[tuple[str, str]] = []

    def fake_save_friday_report(task_title: str, report: str) -> str:
        saved.append((task_title, report))
        return "vault/Jarvis/Friday/report.md"

    monkeypatch.setattr("jarvis.obsidian.save_friday_report", fake_save_friday_report)
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    assert saved == [("alpha", "Plan from Friday")]
    assert "Report saved to Obsidian: vault/Jarvis/Friday/report.md" in capsys.readouterr().out


def test_run_friday_option_writes_to_vault_not_notes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    reports = list((vault / "Jarvis" / "Friday").glob("Raport Fridaya - alpha *.md"))
    assert len(reports) == 1
    assert reports[0].read_text(encoding="utf-8") == "Plan from Friday"
    assert not Path("notes").exists()


def test_run_friday_option_vault_not_set_still_shows_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    output = capsys.readouterr().out
    assert "Plan from Friday" in output
    assert "Error: OBSIDIAN_VAULT_PATH is not set; report not saved" in output
    assert not Path("notes").exists()


def test_run_friday_option_shows_report_when_save_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch, report="Plan from Friday")

    def failing_save(task_title: str, report: str) -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("jarvis.obsidian.save_friday_report", failing_save)
    _feed_input(monkeypatch, "5", "1", "n", "10")
    run()
    output = capsys.readouterr().out
    assert "Plan from Friday" in output
    assert "Error: could not save report to Obsidian (access denied)" in output


DESCRIPTION = "Przeczytaj CLAUDE.md i podsumuj zasady projektu"
DRAFT_BODY = "Przeczytaj plik CLAUDE.md i wypisz najważniejsze zasady projektu."


def _mock_draft_task(
    monkeypatch: pytest.MonkeyPatch, title: str = "Zasady projektu", body: str = DRAFT_BODY
) -> list[str]:
    """Replace agent.draft_task with a fake and return the received descriptions."""
    calls: list[str] = []

    def fake_draft_task(description: str) -> TaskDraft:
        calls.append(description)
        return TaskDraft(title=title, body=body)

    monkeypatch.setattr("jarvis.agent.draft_task", fake_draft_task)
    return calls


def test_create_task_option_saves_approved_draft(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    created: list[tuple[str, str, str]] = []

    def fake_create_task(title: str, description: str, folder: str = "tasks") -> str:
        created.append((title, description, folder))
        return str(Path(folder) / f"{title}.md")

    monkeypatch.setattr("jarvis.tasks.create_task", fake_create_task)
    _feed_input(monkeypatch, "6", DESCRIPTION, "t", "10")
    run()
    assert drafted == [DESCRIPTION]
    assert created == [("Zasady projektu", DRAFT_BODY, "tasks")]
    assert "Task created:" in capsys.readouterr().out


def test_create_task_option_writes_task_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", DESCRIPTION, "t", "10")
    run()
    assert load_task("Zasady projektu") == f"# Zasady projektu\n\n{DRAFT_BODY}"


def test_create_task_option_shows_draft_before_asking(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", DESCRIPTION, "n", "10")
    run()
    output = capsys.readouterr().out
    assert "# Zasady projektu" in output
    assert DRAFT_BODY in output


@pytest.mark.parametrize("answer", ["n", "", "nie", "x"])
def test_create_task_option_rejected_draft_is_not_saved(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", DESCRIPTION, answer, "10")
    run()
    assert list_tasks() == []
    assert "Task not saved." in capsys.readouterr().out


def test_create_task_option_empty_description(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", "   ", "10")
    run()
    assert drafted == []
    assert "Error: task description is empty" in capsys.readouterr().out


def test_create_task_option_handles_friday_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_draft_task(description: str) -> TaskDraft:
        raise RuntimeError("session failed")

    monkeypatch.setattr("jarvis.agent.draft_task", failing_draft_task)
    _feed_input(monkeypatch, "6", DESCRIPTION, "10")
    run()
    assert "Error: Friday failed (session failed)" in capsys.readouterr().out
    assert list_tasks() == []


def test_create_task_option_handles_save_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)

    def failing_create_task(title: str, description: str, folder: str = "tasks") -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("jarvis.tasks.create_task", failing_create_task)
    _feed_input(monkeypatch, "6", DESCRIPTION, "t", "10")
    run()
    assert "Error: could not save task (access denied)" in capsys.readouterr().out


def test_create_task_option_cleans_title(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_draft_task(monkeypatch, title='Zasady: "projektu"/podsumowanie?. ')
    _feed_input(monkeypatch, "6", DESCRIPTION, "t", "10")
    run()
    assert list_tasks() == ["Zasady projektu podsumowanie"]


def test_create_task_option_unusable_title(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch, title="???")
    _feed_input(monkeypatch, "6", DESCRIPTION, "10")
    run()
    assert "Error: Friday returned an unusable task title" in capsys.readouterr().out
    assert list_tasks() == []


def test_create_task_option_never_overwrites_existing_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_task("zasady projektu", "old")
    _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", DESCRIPTION, "t", "10")
    run()
    assert load_task("zasady projektu") == "# zasady projektu\n\nold"
    assert load_task("Zasady projektu (2)") == f"# Zasady projektu (2)\n\n{DRAFT_BODY}"


TASK_PATH = str(Path("tasks") / "Zasady projektu.md")


def test_conversation_creates_task_and_runs_friday(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "n", "exit", "10")
    run()
    assert drafted == [DESCRIPTION]
    assert load_task("Zasady projektu") == f"# Zasady projektu\n\n{DRAFT_BODY}"
    assert calls == [(TASK_PATH, False)]
    assert "Plan from Friday" in capsys.readouterr().out


def test_conversation_passes_write_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "t", "exit", "10")
    run()
    assert calls == [(TASK_PATH, True)]


@pytest.mark.parametrize("word", ["exit", "koniec", "EXIT", "  Koniec  "])
def test_conversation_exit_words_end_loop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], word: str
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch)
    # If the loop did not end, "10" would be treated as a task description.
    _feed_input(monkeypatch, "7", word, "10")
    run()
    assert drafted == []
    assert calls == []
    assert "Back to menu." in capsys.readouterr().out


def test_conversation_handles_several_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    drafted = _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch)
    _feed_input(
        monkeypatch, "7", "first", "t", "n", "second", "t", "n", "koniec", "10"
    )
    run()
    assert drafted == ["first", "second"]
    assert calls == [
        (TASK_PATH, False),
        (str(Path("tasks") / "Zasady projektu (2).md"), False),
    ]


def test_conversation_rejected_draft_returns_to_loop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "7", DESCRIPTION, "n", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert calls == []
    assert list_tasks() == []
    assert "Task not saved." in output
    assert "Back to menu." in output


def test_conversation_empty_description_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "7", "   ", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert drafted == []
    assert "Error: task description is empty" in output
    assert "Back to menu." in output


def test_conversation_draft_error_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_draft_task(description: str) -> TaskDraft:
        raise RuntimeError("draft failed")

    monkeypatch.setattr("jarvis.agent.draft_task", failing_draft_task)
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "7", DESCRIPTION, "exit", "10")
    run()
    output = capsys.readouterr().out
    assert calls == []
    assert "Error: Friday failed (draft failed)" in output
    assert "Back to menu." in output


def test_conversation_save_error_skips_friday(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)
    calls = _mock_run_friday(monkeypatch)

    def failing_create_task(title: str, description: str, folder: str = "tasks") -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("jarvis.tasks.create_task", failing_create_task)
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert calls == []
    assert "Error: could not save task (access denied)" in output
    assert "Back to menu." in output


def test_conversation_friday_error_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)

    def failing_run_friday(
        task_path: str, allow_write: bool = False, approve: Any = None, notify: Any = None
    ) -> str:
        raise RuntimeError("session failed")

    monkeypatch.setattr("jarvis.agent.run_friday", failing_run_friday)
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "n", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert "Error: Friday failed (session failed)" in output
    assert list_tasks() == ["Zasady projektu"]
    assert "Back to menu." in output


def test_conversation_saves_report_to_obsidian(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    _mock_draft_task(monkeypatch)
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "n", "exit", "10")
    run()
    reports = list((vault / "Jarvis" / "Friday").glob("Raport Fridaya - Zasady projektu *.md"))
    assert len(reports) == 1
    assert reports[0].read_text(encoding="utf-8") == "Plan from Friday"


def test_conversation_vault_not_set_keeps_report_in_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_draft_task(monkeypatch)
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "7", DESCRIPTION, "t", "n", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert "Plan from Friday" in output
    assert "Error: OBSIDIAN_VAULT_PATH is not set; report not saved" in output
    assert "Back to menu." in output


# --- research in conversation and session memory -----------------------------

FULL_REPORT = "## Kontekst\n\nTło tematu.\n\n## Szczegóły\n\nDużo szczegółów."
RESEARCH = ResearchResult(
    query="AI news",
    answer="Krótka odpowiedź.",
    key_facts=("Fakt 1", "Fakt 2", "Fakt 3"),
    sources=(Source("Example", "https://example.com"),),
    confidence="średni",
    full_report=FULL_REPORT,
)


def _mock_research(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace research.run_research with a fake returning RESEARCH; record queries."""
    calls: list[str] = []

    def fake_run_research(query: str) -> ResearchResult:
        calls.append(query)
        return RESEARCH

    monkeypatch.setattr("jarvis.research.run_research", fake_run_research)
    return calls


# Daily notes in these tests go to a vault-like folder in the temporary directory.
DIARY = Path("vault") / "Jarvis" / "Dziennik"


def _session(summary: dict[str, list[str]] | None = None) -> SessionMemory:
    """Create a session writing to DIARY with a fake summarizer (no agent call)."""
    data = summary or {"agreed": ["A"], "done": ["B"], "open_questions": [], "next_steps": ["C"]}
    return SessionMemory(folder=DIARY, summarizer=lambda _log: data)


def _session_text() -> str:
    """Return the content of the only daily note in DIARY."""
    files = list(DIARY.glob("????-??-??.md"))
    assert len(files) == 1
    return files[0].read_text(encoding="utf-8")


def test_conversation_research_prefix_runs_research_not_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_research(monkeypatch)
    drafted = _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "7", "szukaj: AI news", "Research: Python 3.14", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert queries == ["AI news", "Python 3.14"]
    assert drafted == []
    assert "Krótka odpowiedź." in output
    assert "Dużo szczegółów." not in output
    assert "Powiedz »rozwiń«, aby zobaczyć szczegóły." in output


def test_conversation_expand_shows_one_section_of_last_research(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _mock_research(monkeypatch)
    _feed_input(monkeypatch, "7", "szukaj: AI news", "rozwiń", "2", "exit", "10")
    run()
    output = capsys.readouterr().out
    assert "1. Kontekst" in output
    assert "2. Szczegóły" in output
    assert "Dużo szczegółów." in output
    assert "Tło tematu." not in output


def test_conversation_expand_without_research(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drafted = _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "7", "rozwiń", "exit", "10")
    run()
    assert drafted == []
    assert "Nothing to expand yet" in capsys.readouterr().out


def test_conversation_empty_research_query(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    queries = _mock_research(monkeypatch)
    _feed_input(monkeypatch, "7", "szukaj:   ", "exit", "10")
    run()
    assert queries == []
    assert "Error: research query is empty" in capsys.readouterr().out


def test_session_records_conversation_without_summary_on_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_research(monkeypatch)
    _mock_draft_task(monkeypatch)
    _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(
        monkeypatch, "7", "szukaj: AI news", DESCRIPTION, "t", "n", "koniec", "10"
    )
    run(_session())
    text = _session_text()
    assert "[rozmowa] Użytkownik: szukaj: AI news" in text
    assert "[research] „AI news”" in text
    assert "**Odpowiedź:** Krótka odpowiedź." in text
    assert "Dużo szczegółów." not in text
    assert "[decyzja] Zapisać zadanie „Zasady projektu”: tak" in text
    assert "[zadanie] Utworzono zadanie „Zasady projektu”" in text
    assert "[decyzja] Zapis plików przez Fridaya przy zadaniu „Zasady projektu”: nie" in text
    assert "[Friday] Wykonano zadanie „Zasady projektu”; raport: tylko w terminalu" in text
    assert "[rozmowa] Koniec trybu rozmowy" in text
    assert "## Podsumowanie dnia" not in text


def test_session_records_rejected_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_draft_task(monkeypatch)
    _feed_input(monkeypatch, "6", DESCRIPTION, "n", "10")
    run(_session())
    assert "[decyzja] Zapisać zadanie „Zasady projektu”: nie" in _session_text()


def test_session_records_manual_task(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "3", "setup", "Install", "10")
    run(_session())
    assert "[zadanie] Utworzono zadanie „setup” ręcznie" in _session_text()


def test_session_records_friday_approvals_blocks_and_automatic_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_task("alpha", "a")
    monkeypatch.setattr("jarvis.agent.ask_in_terminal", lambda decision: False)

    def fake_run_friday(
        task_path: str, allow_write: bool = False, approve: Any = None, notify: Any = None
    ) -> str:
        # Simulate Friday's tool calls being classified by the policy during the session.
        root = agent_module.REPO_ROOT
        approve(decide("Edit", {"file_path": "jarvis/cli.py"}, root, True))
        notify(decide("Write", {"file_path": "notes/plan.md", "content": "x"}, root, True))
        notify(decide("Bash", {"command": "git push"}, root, True))
        notify(decide("Read", {"file_path": "README.md"}, root, True))
        return "report"

    monkeypatch.setattr("jarvis.agent.run_friday", fake_run_friday)
    _feed_input(monkeypatch, "5", "1", "t", "10")
    run(_session())
    text = _session_text()
    assert "[decyzja] Zapis plików przez Fridaya przy zadaniu „alpha”: tak" in text
    assert "[decyzja] Friday: Edytuj plik — jarvis/cli.py: odrzucono" in text
    assert "[Friday] Automatycznie: Utwórz lub nadpisz plik — notes/plan.md" in text
    assert "[Friday] Zablokowano: Uruchom polecenie (push) — git push (Friday nigdy nie wykonuje pusha" in text
    assert "README.md" not in text


def test_session_without_events_leaves_no_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "4", "7", "exit", "10")
    run(_session())
    assert not DIARY.exists()


def test_run_without_session_writes_no_session_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_research(monkeypatch)
    _feed_input(monkeypatch, "7", "szukaj: AI news", "exit", "10")
    run()
    assert not Path("notes").exists()


# --- retention cleanup at startup ----------------------------------------------

TODAY = date(2026, 12, 2)


def _old_daily_notes(*days: str) -> list[Path]:
    """Create old per-session notes (notes/session-<day>-0900.md) for the given dates."""
    Path("notes").mkdir(exist_ok=True)
    paths = [Path("notes") / f"session-{day}-0900.md" for day in days]
    for path in paths:
        path.write_text("old", encoding="utf-8")
    return paths


def test_cleanup_deletes_old_files_after_yes_and_logs_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _old_daily_notes("2026-10-01", "2026-10-02")
    kept = _old_daily_notes("2026-11-20")[0]
    session = SessionMemory(folder=DIARY, now=lambda: datetime(2026, 12, 2, 9, 0), summarizer=lambda _log: {})
    _feed_input(monkeypatch, "t")
    offer_cleanup(session, today=TODAY)
    output = capsys.readouterr().out
    assert "Znaleziono 2 plików starszych niż 30 dni:" in output
    assert not any(path.exists() for path in old)
    assert kept.exists()
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert "[decyzja] Usunięcie 2 plików starszych niż 30 dni: tak" in text
    assert "[retencja] Usunięto 2 plików starszych niż 30 dni." in text


def test_cleanup_keeps_files_after_no_and_logs_decision(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _old_daily_notes("2026-10-01")
    session = SessionMemory(folder=DIARY, now=lambda: datetime(2026, 12, 2, 9, 0), summarizer=lambda _log: {})
    _feed_input(monkeypatch, "n")
    offer_cleanup(session, today=TODAY)
    assert old[0].exists()
    assert "Nothing deleted." in capsys.readouterr().out
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert "[decyzja] Usunięcie 1 plików starszych niż 30 dni: nie" in text
    assert "[retencja]" not in text


def test_cleanup_without_old_files_asks_nothing_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _old_daily_notes("2026-11-30")
    session = SessionMemory(folder=DIARY, summarizer=lambda _log: {})
    _feed_input(monkeypatch)  # any input() call would raise StopIteration
    offer_cleanup(session, today=TODAY)
    assert session.entries == []
    assert not (DIARY / "2026-12-02.md").exists()


def test_cleanup_without_vault_checks_notes_and_shows_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _old_daily_notes("2026-10-01")
    session = SessionMemory(folder=DIARY, now=lambda: datetime(2026, 12, 2, 9, 0), summarizer=lambda _log: {})
    _feed_input(monkeypatch, "t")
    offer_cleanup(session, today=TODAY)
    output = capsys.readouterr().out
    assert "Retention: OBSIDIAN_VAULT_PATH is not set; Obsidian reports not checked." in output
    assert not old[0].exists()


def test_cleanup_reports_files_that_could_not_be_deleted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _old_daily_notes("2026-10-01")
    session = SessionMemory(folder=DIARY, now=lambda: datetime(2026, 12, 2, 9, 0), summarizer=lambda _log: {})
    monkeypatch.setattr(
        "jarvis.retention.delete_files", lambda files: (0, [f"{files[0]}: access denied"])
    )
    _feed_input(monkeypatch, "t")
    offer_cleanup(session, today=TODAY)
    assert "Error: could not delete" in capsys.readouterr().out
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert "[retencja] Nie udało się usunąć 1 z 1 plików." in text


# --- retention at the end of the session and /end-day ------------------------------


def _clocked_session(*moments: str, summarizer: Any = None) -> SessionMemory:
    """Create a session on 2026-12-02 with the given HH:MM times (last one repeats)."""
    values = [datetime.fromisoformat(f"2026-12-02 {m}") for m in moments]

    def now() -> datetime:
        return values.pop(0) if len(values) > 1 else values[0]

    return SessionMemory(folder=DIARY, now=now, summarizer=summarizer or (lambda _log: {}))


@pytest.fixture
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the retention cleanup in cli use 2026-12-02 as today."""

    class FixedDate(date):
        @classmethod
        def today(cls) -> "FixedDate":
            return cls(2026, 12, 2)

    monkeypatch.setattr("jarvis.cli.date", FixedDate)


def test_retention_runs_at_the_end_of_the_session(
    monkeypatch: pytest.MonkeyPatch, fixed_today: None
) -> None:
    old = _old_daily_notes("2026-10-01")[0]
    _feed_input(monkeypatch, "4", "10", "t")
    run(_clocked_session("17:00"))
    assert not old.exists()
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert "[retencja] Usunięto 1 plików starszych niż 30 dni." in text


def test_retention_is_not_offered_at_start(
    monkeypatch: pytest.MonkeyPatch, fixed_today: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _old_daily_notes("2026-10-01")
    _feed_input(monkeypatch, "4", "10", "n")
    run(_clocked_session("17:00"))
    output = capsys.readouterr().out
    assert output.index("No tasks yet.") < output.index("Znaleziono 1 plików")


def test_retention_runs_when_leaving_conversation_and_only_once(
    monkeypatch: pytest.MonkeyPatch, fixed_today: None
) -> None:
    old = _old_daily_notes("2026-10-01")[0]
    # Only one "t": a second cleanup question at menu exit would run out of input.
    _feed_input(monkeypatch, "7", "exit", "t", "10")
    run(_clocked_session("17:00"))
    assert not old.exists()


def test_retention_does_not_write_a_day_summary(
    monkeypatch: pytest.MonkeyPatch, fixed_today: None
) -> None:
    _old_daily_notes("2026-10-01")
    summaries: list[str] = []
    session = _clocked_session("17:00", summarizer=lambda log: summaries.append(log) or {})
    _feed_input(monkeypatch, "3", "setup", "x", "10", "n")
    run(session)
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert "[decyzja] Usunięcie 1 plików starszych niż 30 dni: nie" in text
    assert "## Podsumowanie dnia" not in text
    assert summaries == []


def test_run_without_session_skips_retention(
    monkeypatch: pytest.MonkeyPatch, fixed_today: None
) -> None:
    old = _old_daily_notes("2026-10-01")[0]
    _feed_input(monkeypatch, "10")
    run()
    assert old.exists()


def test_end_day_in_menu_creates_and_replaces_day_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    summary = {"agreed": ["A"], "done": ["B"], "open_questions": [], "next_steps": ["C"]}
    session = _clocked_session("09:00", "09:01", "09:02", summarizer=lambda _log: summary)
    _feed_input(monkeypatch, "3", "setup", "x", "/end-day", "/END-DAY", "10")
    run(session)
    text = (DIARY / "2026-12-02.md").read_text(encoding="utf-8")
    assert text.count("## Podsumowanie dnia") == 1
    assert "### Co ustaliliśmy\n\n- A" in text
    assert text.count("[dzień] Zamknięcie dnia (/end-day)") == 2
    assert text.index("[dzień] Zamknięcie dnia") < text.index("## Podsumowanie dnia")


def test_end_day_in_conversation(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_research(monkeypatch)
    _feed_input(monkeypatch, "7", "szukaj: AI news", "/end-day", "exit", "10")
    run(_session())
    text = _session_text()
    assert "## Podsumowanie dnia" in text
    assert text.index("[rozmowa] Koniec trybu rozmowy") < text.index("## Podsumowanie dnia")


def test_end_day_summarizes_entries_from_several_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "3", "rano", "x", "10")
    run(_clocked_session("09:00"))
    logs: list[str] = []
    _feed_input(monkeypatch, "3", "wieczorem", "y", "/end-day", "10")
    run(_clocked_session("18:00", summarizer=lambda log: logs.append(log) or {}))
    assert len(logs) == 1
    assert "[09:00] [zadanie] Utworzono zadanie „rano”" in logs[0]
    assert "[18:00] [zadanie] Utworzono zadanie „wieczorem”" in logs[0]
    assert "[18:00] [dzień] Zamknięcie dnia (/end-day)" in logs[0]


def test_end_day_without_entries_today(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "/end-day", "10")
    run(_session())
    assert "No entries today — nothing to summarize." in capsys.readouterr().out
    assert not DIARY.exists()


def test_end_day_without_session(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "/end-day", "10")
    run()
    assert "Error: no daily note in this run" in capsys.readouterr().out


def test_menu_shows_end_day_command(capsys: pytest.CaptureFixture[str]) -> None:
    show_menu()
    assert "/end-day = zamknięcie dnia" in capsys.readouterr().out


# --- daily note in the Obsidian vault ------------------------------------------------


def test_daily_note_is_written_to_the_vault_diary_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vault = tmp_path / "my-vault"
    vault.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(vault))
    _feed_input(monkeypatch, "3", "setup", "x", "/end-day", "10")
    summary = {"agreed": ["A"], "done": [], "open_questions": [], "next_steps": []}
    run(SessionMemory(summarizer=lambda _log: summary))
    notes = list((vault / "Jarvis" / "Dziennik").glob("????-??-??.md"))
    assert len(notes) == 1
    text = notes[0].read_text(encoding="utf-8")
    assert "[zadanie] Utworzono zadanie „setup” ręcznie" in text
    assert "## Podsumowanie dnia" in text
    assert not Path("notes").exists()


def test_without_vault_daily_note_is_disabled_and_end_day_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    session = SessionMemory(summarizer=lambda _log: {})
    _feed_input(monkeypatch, "3", "setup", "x", "/end-day", "10")
    run(session)
    output = capsys.readouterr().out
    assert output.count("Daily note disabled: OBSIDIAN_VAULT_PATH is not set") == 1
    assert "Daily note not available" in output
    assert session.path is None
    assert len(session.entries) == 1  # kept in memory only
    assert not DIARY.exists()
    assert not Path("notes").exists()
