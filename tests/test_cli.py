"""Tests for the jarvis.cli module."""

import pytest

from jarvis.cli import get_choice, run, show_menu


def test_show_menu_prints_all_options(capsys: pytest.CaptureFixture[str]) -> None:
    show_menu()
    output = capsys.readouterr().out
    for label in ["1. Dodaj notatkę", "2. Pokaż notatki", "3. Dodaj zadanie",
                  "4. Pokaż zadania", "5. Wyjście"]:
        assert label in output


def test_get_choice_returns_stripped_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "  3  ")
    assert get_choice() == "3"


def test_run_handles_options_and_exits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = iter(["1", "9", "5"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    run()
    output = capsys.readouterr().out
    assert "Not implemented yet" in output
    assert "Invalid choice" in output
