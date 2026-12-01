"""Tests for the jarvis.cli module."""

from pathlib import Path

import pytest

from jarvis.cli import get_choice, run, show_menu
from jarvis.notes import load_note, save_note
from jarvis.tasks import create_task, load_task


@pytest.fixture(autouse=True)
def _work_in_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run every test in a temporary directory so default folders stay out of the repo."""
    monkeypatch.chdir(tmp_path)


def _feed_input(monkeypatch: pytest.MonkeyPatch, *values: str) -> None:
    """Replace input() with a function returning the given values in order."""
    answers = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))


def test_show_menu_prints_all_options(capsys: pytest.CaptureFixture[str]) -> None:
    show_menu()
    output = capsys.readouterr().out
    for label in ["1. Dodaj notatkę", "2. Pokaż notatki", "3. Dodaj zadanie",
                  "4. Pokaż zadania", "5. Wyjście"]:
        assert label in output


def test_get_choice_returns_stripped_input(monkeypatch: pytest.MonkeyPatch) -> None:
    _feed_input(monkeypatch, "  3  ")
    assert get_choice() == "3"


def test_run_invalid_choice_then_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "9", "5")
    run()
    assert "Invalid choice" in capsys.readouterr().out


def test_add_note_saves_note(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "Idea", "Zażółć gęślą jaźń", "5")
    run()
    assert load_note("Idea") == "Zażółć gęślą jaźń"
    assert "Note saved:" in capsys.readouterr().out


def test_show_notes_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    save_note("b", "2")
    save_note("a", "1")
    _feed_input(monkeypatch, "2", "5")
    run()
    output = capsys.readouterr().out
    assert "- a\n- b" in output


def test_show_notes_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "2", "5")
    run()
    assert "No notes yet." in capsys.readouterr().out


def test_add_task_creates_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "3", "setup", "Install dependencies", "5")
    run()
    assert load_task("setup") == "# setup\n\nInstall dependencies"
    assert "Task created:" in capsys.readouterr().out


def test_show_tasks_lists_titles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_task("deploy", "x")
    _feed_input(monkeypatch, "4", "5")
    run()
    assert "- deploy" in capsys.readouterr().out


def test_show_tasks_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "4", "5")
    run()
    assert "No tasks yet." in capsys.readouterr().out


def test_invalid_title_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, "1", "../evil", "x", "5")
    run()
    assert "Error: Invalid note title" in capsys.readouterr().out


def test_file_not_found_shows_error_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise() -> list[str]:
        raise FileNotFoundError(2, "No such file", "notes")

    monkeypatch.setattr("jarvis.notes.list_notes", _raise)
    _feed_input(monkeypatch, "2", "5")
    run()
    assert "Error: file not found (notes)" in capsys.readouterr().out
