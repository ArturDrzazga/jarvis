"""Tests for the jarvis.tasks module."""

from pathlib import Path

import pytest

from jarvis.tasks import create_task, list_tasks, load_task


def test_create_task_creates_folder_and_file(tmp_path: Path) -> None:
    folder = tmp_path / "tasks"
    path = create_task("setup", "Install dependencies", folder=str(folder))
    assert Path(path) == folder / "setup.md"
    assert Path(path).read_text(encoding="utf-8") == "# setup\n\nInstall dependencies"


def test_load_task_returns_content(tmp_path: Path) -> None:
    create_task("zadanie", "Zażółć gęślą jaźń", folder=str(tmp_path))
    assert load_task("zadanie", folder=str(tmp_path)) == "# zadanie\n\nZażółć gęślą jaźń"


def test_load_task_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_task("missing", folder=str(tmp_path))


def test_list_tasks_returns_titles(tmp_path: Path) -> None:
    create_task("b", "2", folder=str(tmp_path))
    create_task("a", "1", folder=str(tmp_path))
    (tmp_path / "ignored.txt").write_text("x", encoding="utf-8")
    assert list_tasks(folder=str(tmp_path)) == ["a", "b"]


def test_list_tasks_missing_folder_returns_empty(tmp_path: Path) -> None:
    assert list_tasks(folder=str(tmp_path / "nope")) == []


@pytest.mark.parametrize("title", ["", "..", "../evil", "sub/task", "sub\\task"])
def test_invalid_title_raises(tmp_path: Path, title: str) -> None:
    with pytest.raises(ValueError):
        create_task(title, "x", folder=str(tmp_path))
