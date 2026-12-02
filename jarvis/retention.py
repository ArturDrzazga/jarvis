"""Retention: find and delete old files that Jarvis created itself.

Only files whose names Jarvis generates are considered, and their age comes
from the date in the file name (not the modification time, which changes on
every edit in Obsidian). Files without such a name, e.g. the user's own notes,
are never touched. Deleting is a separate step, so the caller can ask the
user for approval first.
"""

import os
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from jarvis import obsidian

RETENTION_ENV_VARIABLE = "RETENTION_DAYS"
DEFAULT_RETENTION_DAYS = 30
NOTES_FOLDER = "notes"
_DATE = r"(?P<date>\d{4}-\d{2}-\d{2})"
_SUFFIX = r"(?: \(\d+\))?"
# Only the old per-session notes stay in notes/; daily notes live in the vault.
NOTES_PATTERNS = (
    re.compile(rf"session-{_DATE}-\d{{4}}{_SUFFIX}\.md"),
)
VAULT_PATTERNS: tuple[tuple[Path, re.Pattern[str]], ...] = (
    (obsidian.DIARY_FOLDER, re.compile(rf"{_DATE}\.md")),
    (
        obsidian.FRIDAY_FOLDER,
        re.compile(rf"{re.escape(obsidian.REPORT_TITLE_PREFIX)}.+ {_DATE}{_SUFFIX}\.md"),
    ),
    (
        obsidian.RESEARCH_FOLDER,
        re.compile(rf"{re.escape(obsidian.RESEARCH_TITLE_PREFIX)}.+ {_DATE}{_SUFFIX}\.md"),
    ),
)


@dataclass(frozen=True)
class RetentionScan:
    """Result of looking for old files.

    Attributes:
        files: Files older than the retention period, oldest first.
        vault_skipped: Why the Obsidian folders were not scanned, or None.
    """

    files: list[Path] = field(default_factory=list)
    vault_skipped: str | None = None


def retention_days() -> int:
    """Return the retention period in days from RETENTION_DAYS (default 30).

    An invalid value or one below 1 prints a warning and falls back to the
    default, so a typo can never delete everything.
    """
    raw = os.environ.get(RETENTION_ENV_VARIABLE, "").strip()
    if not raw:
        return DEFAULT_RETENTION_DAYS
    try:
        days = int(raw)
    except ValueError:
        days = 0
    if days < 1:
        print(
            f"Warning: {RETENTION_ENV_VARIABLE}={raw!r} is not a whole number of days "
            f"of at least 1; using {DEFAULT_RETENTION_DAYS}."
        )
        return DEFAULT_RETENTION_DAYS
    return days


def _file_date(name: str, pattern: re.Pattern[str]) -> date | None:
    """Return the date from a file name matching the pattern, or None."""
    match = pattern.fullmatch(name)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group("date"))
    except ValueError:
        return None


def _old_files(folder: Path, patterns: tuple[re.Pattern[str], ...], cutoff: date) -> list[tuple[date, Path]]:
    """Return (date, path) for files directly in folder that match a pattern and are older than cutoff."""
    if not folder.is_dir():
        return []
    found: list[tuple[date, Path]] = []
    for path in folder.iterdir():
        if not path.is_file():
            continue
        for pattern in patterns:
            day = _file_date(path.name, pattern)
            if day is not None and day < cutoff:
                found.append((day, path))
                break
    return found


def find_old_files(today: date, days: int, notes_folder: str = NOTES_FOLDER) -> RetentionScan:
    """Find Jarvis files older than the retention period.

    Scans old session notes (session-*.md) in notes_folder, and in the Obsidian
    vault the daily notes (Jarvis/Dziennik/YYYY-MM-DD.md) and Friday and
    research reports. A file is old when the date in its name is more than
    ``days`` days before today; today's files are never old.

    Args:
        today: The current date.
        days: Retention period in days (at least 1).
        notes_folder: Folder with old session notes.

    Returns:
        The old files and, if the vault is not configured, why it was skipped.
    """
    cutoff = today - timedelta(days=days)
    found = _old_files(Path(notes_folder), NOTES_PATTERNS, cutoff)
    vault_skipped: str | None = None
    try:
        vault = obsidian.get_vault_path()
    except obsidian.VaultConfigError as error:
        vault_skipped = str(error)
    else:
        for subfolder, pattern in VAULT_PATTERNS:
            found += _old_files(vault / subfolder, (pattern,), cutoff)
    found.sort(key=lambda item: (item[0], str(item[1])))
    return RetentionScan([path for _, path in found], vault_skipped)


def delete_files(files: list[Path]) -> tuple[int, list[str]]:
    """Delete the given files permanently.

    Args:
        files: Files to delete (as returned by find_old_files).

    Returns:
        The number of deleted files and error messages for the ones that failed.
    """
    deleted = 0
    errors: list[str] = []
    for path in files:
        try:
            path.unlink()
        except OSError as error:
            errors.append(f"{path}: {error}")
        else:
            deleted += 1
    return deleted, errors
