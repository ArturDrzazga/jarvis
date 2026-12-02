"""Tests for the jarvis.cli module."""

from pathlib import Path

import pytest

from jarvis import obsidian
from jarvis.cli import get_choice, run, show_menu
from jarvis.notes import load_note, save_note
from jarvis.tasks import create_task, load_task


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

    def fake_run_friday(task_path: str, allow_write: bool = False) -> str:
        calls.append((task_path, allow_write))
        return report

    monkeypatch.setattr("jarvis.agent.run_friday", fake_run_friday)
    return calls


def test_show_menu_prints_all_options(capsys: pytest.CaptureFixture[str]) -> None:
    show_menu()
    output = capsys.readouterr().out
    for label in ["1. Dodaj notatkę", "2. Pokaż notatki", "3. Dodaj zadanie",
                  "4. Pokaż zadania", "5. Uruchom Fridaya na zadaniu", "6. Wyjście"]:
        assert label in output


def test_get_choice_returns_stripped_input(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "  3  ")
    assert get_choice() == "3"


def test_run_invalid_choice_then_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "9", "6")
    run()
    assert "Invalid choice" in capsys.readouterr().out


def test_add_note_saves_note(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "Idea", "Zażółć gęślą jaźń", "6")
    run()
    assert load_note("Idea") == "Zażółć gęślą jaźń"
    assert "Note saved:" in capsys.readouterr().out


def test_show_notes_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    save_note("b", "2")
    save_note("a", "1")
    _feed_input(monkeypatch, "2", "6")
    run()
    output = capsys.readouterr().out
    assert "- a\n- b" in output


def test_show_notes_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "2", "6")
    run()
    assert "No notes yet." in capsys.readouterr().out


def test_add_task_creates_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "3", "setup", "Install dependencies", "6")
    run()
    assert load_task("setup") == "# setup\n\nInstall dependencies"
    assert "Task created:" in capsys.readouterr().out


def test_show_tasks_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("deploy", "x")
    _feed_input(monkeypatch, "4", "6")
    run()
    assert "- deploy" in capsys.readouterr().out


def test_show_tasks_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "4", "6")
    run()
    assert "No tasks yet." in capsys.readouterr().out


def test_invalid_title_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "../evil", "x", "6")
    run()
    assert "Error: Invalid note title" in capsys.readouterr().out


def test_file_not_found_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise() -> list[str]:
        raise FileNotFoundError(2, "No such file", "notes")

    monkeypatch.setattr("jarvis.notes.list_notes", _raise)
    _feed_input(monkeypatch, "2", "6")
    run()
    assert "Error: file not found (notes)" in capsys.readouterr().out


def test_run_friday_option_calls_agent_with_task_path(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    create_task("beta", "b")
    calls = _mock_run_friday(monkeypatch, report="Plan from Friday")
    _feed_input(monkeypatch, "5", "2", "n", "6")
    run()
    assert calls == [(str(Path("tasks") / "beta.md"), False)]
    assert "Plan from Friday" in capsys.readouterr().out


def test_run_friday_option_without_tasks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "6")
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
    _feed_input(monkeypatch, "5", answer, "6")
    run()
    assert calls == []
    assert "Invalid task number" in capsys.readouterr().out


def test_run_friday_option_handles_agent_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")

    def failing_run_friday(task_path: str, allow_write: bool = False) -> str:
        raise RuntimeError("session failed")

    monkeypatch.setattr("jarvis.agent.run_friday", failing_run_friday)
    _feed_input(monkeypatch, "5", "1", "n", "6")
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
    _feed_input(monkeypatch, "5", "1", answer, "6")
    run()
    assert calls == [(str(Path("tasks") / "alpha.md"), expected)]


def test_run_friday_option_announces_write_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "1", "t", "6")
    run()
    assert "Write mode on: tasks/ and notes/ only" in capsys.readouterr().out


def test_run_friday_option_read_only_has_no_write_notice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("alpha", "a")
    _mock_run_friday(monkeypatch)
    _feed_input(monkeypatch, "5", "1", "n", "6")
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
    _feed_input(monkeypatch, "5", "1", "n", "6")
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
    _feed_input(monkeypatch, "5", "1", "n", "6")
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
    _feed_input(monkeypatch, "5", "1", "n", "6")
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
    _feed_input(monkeypatch, "5", "1", "n", "6")
    run()
    output = capsys.readouterr().out
    assert "Plan from Friday" in output
    assert "Error: could not save report to Obsidian (access denied)" in output
