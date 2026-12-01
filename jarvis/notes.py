"""Simple Markdown note storage for Jarvis."""

from pathlib import Path

NOTE_EXTENSION = ".md"


def _note_path(title: str, folder: str) -> Path:
    """Build the path for a note and reject unsafe titles.

    Raises:
        ValueError: If the title is empty or contains path components.
    """
    if not title or title in (".", "..") or "/" in title or "\\" in title:
        raise ValueError(f"Invalid note title: {title!r}")
    return Path(folder) / f"{title}{NOTE_EXTENSION}"


def save_note(title: str, content: str, folder: str = "notes") -> str:
    """Save a note as a Markdown file, overwriting any existing note with the same title.

    Args:
        title: Note title, used as the file name (without extension).
        content: Note content in Markdown.
        folder: Directory where notes are stored; created if missing.

    Returns:
        Path to the saved file as a string.

    Raises:
        ValueError: If the title is empty or contains path components.
    """
    path = _note_path(title, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return str(path)


def load_note(title: str, folder: str = "notes") -> str:
    """Load the content of a note.

    Args:
        title: Note title (file name without extension).
        folder: Directory where notes are stored.

    Returns:
        The note content.

    Raises:
        FileNotFoundError: If the note does not exist.
        ValueError: If the title is empty or contains path components.
    """
    path = _note_path(title, folder)
    if not path.is_file():
        raise FileNotFoundError(f"Note not found: {path}")
    return path.read_text(encoding="utf-8")


def list_notes(folder: str = "notes") -> list[str]:
    """List the titles of all notes in a folder.

    Args:
        folder: Directory where notes are stored.

    Returns:
        Sorted list of note titles (file names without the .md extension).
        Returns an empty list if the folder does not exist.
    """
    directory = Path(folder)
    if not directory.is_dir():
        return []
    return sorted(p.stem for p in directory.glob(f"*{NOTE_EXTENSION}") if p.is_file())
