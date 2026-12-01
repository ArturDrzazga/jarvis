"""Tests for the jarvis.notes module."""

from pathlib import Path

import pytest

from jarvis.notes import list_notes, load_note, save_note


def test_save_note_creates_folder_and_file(tmp_path: Path) -> None:
    folder = tmp_path / "notes"
    path = save_note("hello", "# Hello", folder=str(folder))
    assert Path(path) == folder / "hello.md"
    assert Path(path).read_text(encoding="utf-8") == "# Hello"


def test_load_note_returns_content(tmp_path: Path) -> None:
    save_note("idea", "Zażółć gęślą jaźń", folder=str(tmp_path))
    assert load_note("idea", folder=str(tmp_path)) == "Zażółć gęślą jaźń"


def test_load_note_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_note("missing", folder=str(tmp_path))


def test_list_notes_returns_titles(tmp_path: Path) -> None:
    save_note("b", "2", folder=str(tmp_path))
    save_note("a", "1", folder=str(tmp_path))
    (tmp_path / "ignored.txt").write_text("x", encoding="utf-8")
    assert list_notes(folder=str(tmp_path)) == ["a", "b"]


def test_list_notes_missing_folder_returns_empty(tmp_path: Path) -> None:
    assert list_notes(folder=str(tmp_path / "nope")) == []


@pytest.mark.parametrize("title", ["", "..", "../evil", "sub/note", "sub\\note"])
def test_invalid_title_raises(tmp_path: Path, title: str) -> None:
    with pytest.raises(ValueError):
        save_note(title, "x", folder=str(tmp_path))
