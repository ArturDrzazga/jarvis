"""Save Jarvis output into the user's Obsidian vault."""

import os
from datetime import date
from pathlib import Path

VAULT_ENV_VARIABLE = "OBSIDIAN_VAULT_PATH"
FRIDAY_FOLDER = Path("Jarvis") / "Friday"
RESEARCH_FOLDER = Path("Jarvis") / "Research"
DIARY_FOLDER = Path("Jarvis") / "Dziennik"
REPORT_TITLE_PREFIX = "Raport Fridaya - "
RESEARCH_TITLE_PREFIX = "Research - "
MARKDOWN_EXTENSION = ".md"


class VaultConfigError(Exception):
    """Raised when the Obsidian vault path is missing or invalid."""


def get_vault_path() -> Path:
    """Return the Obsidian vault directory from the environment.

    The vault itself is never created here, so a typo in the path cannot
    produce a stray directory.

    Returns:
        Path to an existing vault directory.

    Raises:
        VaultConfigError: If the variable is not set or the directory does not exist.
    """
    value = os.environ.get(VAULT_ENV_VARIABLE, "").strip()
    if not value:
        raise VaultConfigError(f"{VAULT_ENV_VARIABLE} is not set")
    vault = Path(value).expanduser()
    if not vault.is_dir():
        raise VaultConfigError(f"Obsidian vault not found: {vault}")
    return vault


def _report_path(folder: Path, stem: str) -> Path:
    """Build a report path from a file stem that does not collide with an existing file."""
    path = folder / f"{stem}{MARKDOWN_EXTENSION}"
    counter = 2
    while path.exists():
        path = folder / f"{stem} ({counter}){MARKDOWN_EXTENSION}"
        counter += 1
    return path


def save_report(
    subfolder: Path, prefix: str, title: str, report: str, day: date | None = None
) -> str:
    """Save a report as a new Markdown file in a vault subfolder.

    The file is named ``<prefix><title> <YYYY-MM-DD>.md``. Existing files are
    never overwritten: a second report on the same day gets a `` (2)`` suffix,
    and so on. The subfolder is created if missing; the vault itself is not.

    Args:
        subfolder: Folder inside the vault, e.g. ``Jarvis/Friday``.
        prefix: Text put before the title in the file name.
        title: Report title used in the file name.
        report: Report text.
        day: Date used in the file name; defaults to today.

    Returns:
        Path to the saved file as a string.

    Raises:
        VaultConfigError: If the vault path is not configured or does not exist.
        ValueError: If the title is empty or contains path components.
        OSError: If the folder or file cannot be written.
    """
    if not title or title in (".", "..") or "/" in title or "\\" in title:
        raise ValueError(f"Invalid report title: {title!r}")
    folder = get_vault_path() / subfolder
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{prefix}{title} {(day or date.today()).isoformat()}"
    path = _report_path(folder, stem)
    # Mode "x" fails instead of overwriting if the file appeared in the meantime.
    with path.open("x", encoding="utf-8") as file:
        file.write(report)
    return str(path)


def save_friday_report(task_title: str, report: str, day: date | None = None) -> str:
    """Save Friday's report to ``<vault>/Jarvis/Friday/``.

    The file is named ``Raport Fridaya - <task title> <YYYY-MM-DD>.md``;
    see save_report for the naming and no-overwrite rules.

    Args:
        task_title: Title of the task Friday worked on.
        report: Friday's report text.
        day: Date used in the file name; defaults to today.

    Returns:
        Path to the saved file as a string.

    Raises:
        VaultConfigError: If the vault path is not configured or does not exist.
        ValueError: If the task title is empty or contains path components.
        OSError: If the folder or file cannot be written.
    """
    return save_report(FRIDAY_FOLDER, REPORT_TITLE_PREFIX, task_title, report, day)


def save_research_report(topic: str, report: str, day: date | None = None) -> str:
    """Save a web research report to ``<vault>/Jarvis/Research/``.

    The file is named ``Research - <topic> <YYYY-MM-DD>.md``;
    see save_report for the naming and no-overwrite rules.

    Args:
        topic: Research topic used in the file name (must be file-name safe).
        report: Research report text.
        day: Date used in the file name; defaults to today.

    Returns:
        Path to the saved file as a string.

    Raises:
        VaultConfigError: If the vault path is not configured or does not exist.
        ValueError: If the topic is empty or contains path components.
        OSError: If the folder or file cannot be written.
    """
    return save_report(RESEARCH_FOLDER, RESEARCH_TITLE_PREFIX, topic, report, day)
