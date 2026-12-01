"""Simple Markdown task storage for Jarvis."""

from jarvis.notes import list_notes, load_note, save_note


def create_task(title: str, description: str, folder: str = "tasks") -> str:
    """Create a task as a Markdown file, overwriting any existing task with the same title.

    The file content has the form ``# {title}`` followed by a blank line and the description.

    Args:
        title: Task title, used as the file name (without extension) and as the heading.
        description: Task description in Markdown.
        folder: Directory where tasks are stored; created if missing.

    Returns:
        Path to the saved file as a string.

    Raises:
        ValueError: If the title is empty or contains path components.
    """
    content = f"# {title}\n\n{description}"
    return save_note(title, content, folder=folder)


def load_task(title: str, folder: str = "tasks") -> str:
    """Load the content of a task.

    Args:
        title: Task title (file name without extension).
        folder: Directory where tasks are stored.

    Returns:
        The full task file content, including the heading.

    Raises:
        FileNotFoundError: If the task does not exist.
        ValueError: If the title is empty or contains path components.
    """
    return load_note(title, folder=folder)


def list_tasks(folder: str = "tasks") -> list[str]:
    """List the titles of all tasks in a folder.

    Args:
        folder: Directory where tasks are stored.

    Returns:
        Sorted list of task titles (file names without the .md extension).
        Returns an empty list if the folder does not exist.
    """
    return list_notes(folder=folder)
