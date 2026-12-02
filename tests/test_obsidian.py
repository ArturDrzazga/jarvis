"""Tests for the jarvis.obsidian module (temporary directories only, never the real vault)."""

from datetime import date
from pathlib import Path

import pytest

from jarvis import obsidian
from jarvis.obsidian import (
    VaultConfigError,
    get_vault_path,
    save_friday_report,
    save_research_report,
)

DAY = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def _no_real_vault(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure no test can reach the user's real Obsidian vault."""
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Create a temporary vault and point the environment variable at it."""
    path = tmp_path / "vault"
    path.mkdir()
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(path))
    return path


def test_get_vault_path_not_set() -> None:
    with pytest.raises(VaultConfigError, match="OBSIDIAN_VAULT_PATH is not set"):
        get_vault_path()


def test_get_vault_path_missing_directory_is_not_created(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "no-such-vault"
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(missing))
    with pytest.raises(VaultConfigError, match="vault not found"):
        save_friday_report("alpha", "report", day=DAY)
    assert not missing.exists()


def test_get_vault_path_returns_existing_directory(vault: Path) -> None:
    assert get_vault_path() == vault


def test_save_friday_report_creates_dated_file_in_subfolder(vault: Path) -> None:
    path = Path(save_friday_report("alpha", "Zażółć gęślą jaźń", day=DAY))
    assert path == vault / "Jarvis" / "Friday" / "Raport Fridaya - alpha 2026-12-02.md"
    assert path.read_text(encoding="utf-8") == "Zażółć gęślą jaźń"


def test_save_friday_report_never_overwrites(vault: Path) -> None:
    first = Path(save_friday_report("alpha", "first", day=DAY))
    second = Path(save_friday_report("alpha", "second", day=DAY))
    third = Path(save_friday_report("alpha", "third", day=DAY))
    assert second.name == "Raport Fridaya - alpha 2026-12-02 (2).md"
    assert third.name == "Raport Fridaya - alpha 2026-12-02 (3).md"
    assert first.read_text(encoding="utf-8") == "first"
    assert second.read_text(encoding="utf-8") == "second"


def test_save_friday_report_defaults_to_today(vault: Path) -> None:
    path = Path(save_friday_report("alpha", "report"))
    assert date.today().isoformat() in path.name


@pytest.mark.parametrize("title", ["", ".", "..", "../evil", "a\\b"])
def test_save_friday_report_rejects_unsafe_title(vault: Path, title: str) -> None:
    with pytest.raises(ValueError, match="Invalid report title"):
        save_friday_report(title, "report", day=DAY)


def test_save_friday_report_still_uses_friday_folder(vault: Path) -> None:
    path = Path(save_friday_report("alpha", "report", day=DAY))
    assert path.parent == vault / "Jarvis" / "Friday"


def test_save_research_report_creates_dated_file_in_research_folder(vault: Path) -> None:
    path = Path(save_research_report("Nowości AI", "Podsumowanie", day=DAY))
    assert path == vault / "Jarvis" / "Research" / "Research - Nowości AI 2026-12-02.md"
    assert path.read_text(encoding="utf-8") == "Podsumowanie"


def test_save_research_report_never_overwrites(vault: Path) -> None:
    first = Path(save_research_report("AI", "first", day=DAY))
    second = Path(save_research_report("AI", "second", day=DAY))
    assert second.name == "Research - AI 2026-12-02 (2).md"
    assert first.read_text(encoding="utf-8") == "first"


def test_save_research_report_requires_vault() -> None:
    with pytest.raises(VaultConfigError, match="OBSIDIAN_VAULT_PATH is not set"):
        save_research_report("AI", "report", day=DAY)
