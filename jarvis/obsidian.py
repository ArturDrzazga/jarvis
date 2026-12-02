"""Save Jarvis output into the user's Obsidian vault."""

import os
from datetime import date
from pathlib import Path

VAULT_ENV_VARIABLE = "OBSIDIAN_VAULT_PATH"
FRIDAY_FOLDER = Path("Jarvis") / "Friday"
REPORT_TITLE_PREFIX = "Raport Fridaya - "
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


def _report_path(folder: Path, task_title: str, day: date) -> Path:
    """Build a report path that does not collide with an existing file."""
    stem = f"{REPORT_TITLE_PREFIX}{task_title} {day.isoformat()}"
    path = folder / f"{stem}{MARKDOWN_EXTENSION}"
    counter = 2
    while path.exists():
        path = folder / f"{stem} ({counter}){MARKDOWN_EXTENSION}"
        counter += 1
    return path


def save_friday_report(task_title: str, report: str, day: date | None = None) -> str:
    """Save Friday's report as a new Markdown file in the vault.

    The file goes to ``<vault>/Jarvis/Friday/`` and is named
    ``Raport Fridaya - <task title> <YYYY-MM-DD>.md``. Existing files are never
    overwritten: a second report on the same day gets a `` (2)`` suffix, and so on.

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
    if not task_title or task_title in (".", "..") or "/" in task_title or "\\" in task_title:
        raise ValueError(f"Invalid task title: {task_title!r}")
    folder = get_vault_path() / FRIDAY_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = _report_path(folder, task_title, day or date.today())
    # Mode "x" fails instead of overwriting if the file appeared in the meantime.
    with path.open("x", encoding="utf-8") as file:
        file.write(report)
    return str(path)
