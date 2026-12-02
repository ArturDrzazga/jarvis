"""Tests for the jarvis.retention module (temporary directories, never the real vault)."""

from datetime import date
from pathlib import Path

import pytest

from jarvis import obsidian, retention
from jarvis.retention import delete_files, find_old_files, retention_days

TODAY = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Work in a temporary directory without the real vault or a retention override."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)
    monkeypatch.delenv(retention.RETENTION_ENV_VARIABLE, raising=False)


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Create a temporary vault and point the environment variable at it."""
    path = tmp_path / "vault"
    path.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(path))
    return path


def _touch(*paths: Path) -> list[Path]:
    """Create small files (and their folders)."""
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    return list(paths)


# --- RETENTION_DAYS -------------------------------------------------------------


def test_retention_days_defaults_to_30() -> None:
    assert retention_days() == 30


def test_retention_days_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RETENTION_DAYS", " 7 ")
    assert retention_days() == 7


@pytest.mark.parametrize("value", ["abc", "0", "-5", "1.5"])
def test_retention_days_invalid_value_falls_back_to_30(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    monkeypatch.setenv("RETENTION_DAYS", value)
    assert retention_days() == 30
    assert "Warning: RETENTION_DAYS=" in capsys.readouterr().out


# --- finding old files ------------------------------------------------------------


def test_finds_old_session_notes_in_notes_folder() -> None:
    old = _touch(
        Path("notes/session-2026-10-15-0930.md"),
        Path("notes/session-2026-10-15-0930 (2).md"),
    )
    _touch(Path("notes/session-2026-11-20-0800.md"))
    assert find_old_files(TODAY, 30).files == sorted(old, key=str)


def test_daily_notes_in_notes_folder_are_no_longer_jarvis_files() -> None:
    _touch(Path("notes/2026-10-01.md"))
    assert find_old_files(TODAY, 30).files == []


def test_finds_old_daily_notes_in_the_vault_diary(vault: Path) -> None:
    diary = vault / "Jarvis" / "Dziennik"
    old = _touch(diary / "2026-10-01.md", diary / "2026-09-30.md")
    _touch(diary / "2026-11-20.md", diary / "Moje przemyślenia.md", diary / "2026-10-01 spotkanie.md")
    assert sorted(find_old_files(TODAY, 30).files) == sorted(old)


def test_keeps_files_from_today_and_within_retention(vault: Path) -> None:
    diary = vault / "Jarvis" / "Dziennik"
    _touch(
        diary / "2026-12-02.md",  # today
        diary / "2026-11-02.md",  # exactly 30 days old
        Path("notes/session-2026-12-02-0800.md"),
    )
    assert find_old_files(TODAY, 30).files == []
    assert find_old_files(TODAY, 1).files == [diary / "2026-11-02.md"]


def test_never_touches_manual_notes_or_files_without_a_date_pattern() -> None:
    _touch(
        Path("notes/Pomysł.md"),
        Path("notes/2026-10-01 spotkanie.md"),
        Path("notes/2026-13-45.md"),  # not a real date
        Path("notes/2026-10-01.txt"),
        Path("notes/archiwum/2026-10-01.md"),  # subfolders are not scanned
    )
    assert find_old_files(TODAY, 30).files == []


def test_finds_old_obsidian_reports_only(vault: Path) -> None:
    friday = vault / "Jarvis" / "Friday"
    research = vault / "Jarvis" / "Research"
    old = _touch(
        friday / "Raport Fridaya - setup 2026-10-01.md",
        friday / "Raport Fridaya - setup 2026-10-01 (2).md",
        research / "Research - AI 2026-09-30.md",
    )
    _touch(
        friday / "Raport Fridaya - setup 2026-12-01.md",
        friday / "Moja notatka 2026-10-01.md",
        research / "Research - AI.md",
        vault / "Jarvis" / "Inne" / "Research - AI 2026-09-30.md",
    )
    scan = find_old_files(TODAY, 30)
    assert scan.vault_skipped is None
    assert sorted(scan.files) == sorted(old)


def test_without_vault_skips_obsidian_but_still_checks_notes() -> None:
    _touch(Path("notes/session-2026-10-01-0900.md"))
    scan = find_old_files(TODAY, 30)
    assert scan.files == [Path("notes/session-2026-10-01-0900.md")]
    assert scan.vault_skipped == "OBSIDIAN_VAULT_PATH is not set"


def test_missing_folders_are_not_an_error(vault: Path) -> None:
    scan = find_old_files(TODAY, 30)
    assert scan.files == []
    assert scan.vault_skipped is None


# --- deleting -----------------------------------------------------------------------


def test_delete_files_removes_files_and_reports_failures() -> None:
    files = _touch(Path("notes/2026-10-01.md"), Path("notes/2026-10-02.md"))
    missing = Path("notes/2026-10-03.md")
    deleted, errors = delete_files([*files, missing])
    assert deleted == 2
    assert not any(path.exists() for path in files)
    assert len(errors) == 1
    assert str(missing) in errors[0]
