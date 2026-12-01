"""Basic terminal menu for Jarvis."""

from collections.abc import Callable

from jarvis import notes, tasks

MENU_OPTIONS: dict[str, str] = {
    "1": "Dodaj notatkę",
    "2": "Pokaż notatki",
    "3": "Dodaj zadanie",
    "4": "Pokaż zadania",
    "5": "Wyjście",
}

EXIT_CHOICE = "5"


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


ACTIONS: dict[str, Callable[[], None]] = {
    "1": add_note,
    "2": show_notes,
    "3": add_task,
    "4": show_tasks,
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
