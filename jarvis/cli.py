"""Basic terminal menu for Jarvis."""

from collections.abc import Callable
from pathlib import Path

from jarvis import agent, notes, obsidian, tasks

MENU_OPTIONS: dict[str, str] = {
    "1": "Dodaj notatkę",
    "2": "Pokaż notatki",
    "3": "Dodaj zadanie",
    "4": "Pokaż zadania",
    "5": "Uruchom Fridaya na zadaniu",
    "6": "Wyjście",
}

EXIT_CHOICE = "6"
TASKS_FOLDER = "tasks"
WRITE_YES_ANSWERS = ("t", "tak", "y", "yes")


def show_menu() -> None:
    """Print the main menu to the terminal."""
    print()
    for key, label in MENU_OPTIONS.items():
        print(f"{key}. {label}")


def get_choice() -> str:
    """Read the user's menu choice from standard input.

    Returns:
        The entered choice with surrounding whitespace removed.
    """
    return input("> ").strip()


def _print_titles(titles: list[str], empty_message: str) -> None:
    """Print a bulleted list of titles, or a message if the list is empty."""
    if not titles:
        print(empty_message)
        return
    for title in titles:
        print(f"- {title}")


def add_note() -> None:
    """Ask for a note title and content, then save the note."""
    title = input("Note title: ").strip()
    content = input("Note content: ")
    path = notes.save_note(title, content)
    print(f"Note saved: {path}")


def show_notes() -> None:
    """Print the titles of all saved notes."""
    _print_titles(notes.list_notes(), "No notes yet.")


def add_task() -> None:
    """Ask for a task title and description, then create the task."""
    title = input("Task title: ").strip()
    description = input("Task description: ")
    path = tasks.create_task(title, description)
    print(f"Task created: {path}")


def show_tasks() -> None:
    """Print the titles of all saved tasks."""
    _print_titles(tasks.list_tasks(), "No tasks yet.")


def _select_task(titles: list[str]) -> str | None:
    """Show numbered task titles and ask the user to pick one.

    Args:
        titles: Task titles to choose from; must not be empty.

    Returns:
        The selected title, or None if the input is not a valid task number.
    """
    for number, title in enumerate(titles, start=1):
        print(f"{number}. {title}")
    answer = input("Task number: ").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(titles):
        print("Invalid task number")
        return None
    return titles[int(answer) - 1]


def _ask_allow_write() -> bool:
    """Ask whether Friday may write files during this run.

    Returns:
        True only for an explicit yes; any other answer keeps Friday read-only.
    """
    answer = input("Pozwolić Fridayowi na zapis plików? (t/n): ").strip().lower()
    return answer in WRITE_YES_ANSWERS


def _save_report(task_title: str, report: str) -> None:
    """Save Friday's report to the Obsidian vault and tell the user the result.

    A failed save is reported to the user but never raised, so the menu
    keeps running and the report already shown stays visible.

    Args:
        task_title: Title of the task Friday worked on.
        report: Friday's report text.
    """
    try:
        path = obsidian.save_friday_report(task_title, report)
    except obsidian.VaultConfigError as error:
        print(f"Error: {error}; report not saved")
        return
    except (OSError, ValueError) as error:
        print(f"Error: could not save report to Obsidian ({error})")
        return
    print(f"Report saved to Obsidian: {path}")


def run_friday_on_task() -> None:
    """Let the user pick a task, run Friday on it and save the report to Obsidian.

    Friday is read-only unless the user explicitly allows writes for this run;
    even then each change is limited to tasks/ and notes/ and needs approval
    (see jarvis.agent). Authentication uses the claude.ai login.
    """
    titles = tasks.list_tasks(TASKS_FOLDER)
    if not titles:
        print("No tasks yet.")
        return
    title = _select_task(titles)
    if title is None:
        return
    allow_write = _ask_allow_write()
    if allow_write:
        print("Write mode on: tasks/ and notes/ only, each change needs your approval.")
    task_path = str(Path(TASKS_FOLDER) / f"{title}{notes.NOTE_EXTENSION}")
    print(f"Friday is working on: {title} ...")
    try:
        report = agent.run_friday(task_path, allow_write=allow_write)
    # Any failure inside the SDK session must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: Friday failed ({error})")
        return
    print()
    print("=== Friday's report ===")
    print(report)
    print()
    _save_report(title, report)


ACTIONS: dict[str, Callable[[], None]] = {
    "1": add_note,
    "2": show_notes,
    "3": add_task,
    "4": show_tasks,
    "5": run_friday_on_task,
}


def run() -> None:
    """Run the main menu loop until the user chooses to exit."""
    while True:
        show_menu()
        choice = get_choice()
        if choice == EXIT_CHOICE:
            break
        action = ACTIONS.get(choice)
        if action is None:
            print("Invalid choice")
            continue
        try:
            action()
        except FileNotFoundError as error:
            print(f"Error: file not found ({error.filename or error})")
        except ValueError as error:
            print(f"Error: {error}")
