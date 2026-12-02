"""Basic terminal menu for Jarvis."""

from collections.abc import Callable
from pathlib import Path

from jarvis import agent, notes, obsidian, research, tasks

MENU_OPTIONS: dict[str, str] = {
    "1": "Dodaj notatkę",
    "2": "Pokaż notatki",
    "3": "Dodaj zadanie",
    "4": "Pokaż zadania",
    "5": "Uruchom Fridaya na zadaniu",
    "6": "Utwórz zadanie z opisu",
    "7": "Tryb rozmowy",
    "8": "Research w internecie",
    "9": "Wyjście",
}

EXIT_CHOICE = "9"
TASKS_FOLDER = "tasks"
YES_ANSWERS = ("t", "tak", "y", "yes")
CONVERSATION_EXIT_WORDS = ("exit", "koniec")
INVALID_TITLE_CHARS = '<>:"/\\|?*'
MAX_TITLE_LENGTH = 60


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


def _ask_yes(question: str) -> bool:
    """Ask a yes/no question.

    Args:
        question: Prompt shown to the user.

    Returns:
        True only for an explicit yes; any other answer counts as no.
    """
    answer = input(question).strip().lower()
    return answer in YES_ANSWERS


def _ask_allow_write() -> bool:
    """Ask whether Friday may write files during this run.

    Returns:
        True only for an explicit yes; any other answer keeps Friday read-only.
    """
    return _ask_yes("Pozwolić Fridayowi na zapis plików? (t/n): ")


def _save_to_obsidian(save: Callable[[str, str], str], title: str, content: str) -> None:
    """Save a report with the given Obsidian function and tell the user the result.

    A failed save is reported to the user but never raised, so the menu
    keeps running and the report already shown stays visible.

    Args:
        save: Function from jarvis.obsidian taking (title, content) and returning a path.
        title: Title used in the file name.
        content: Report text.
    """
    try:
        path = save(title, content)
    except obsidian.VaultConfigError as error:
        print(f"Error: {error}; report not saved")
        return
    except (OSError, ValueError) as error:
        print(f"Error: could not save report to Obsidian ({error})")
        return
    print(f"Report saved to Obsidian: {path}")


def _save_report(task_title: str, report: str) -> None:
    """Save Friday's report to <vault>/Jarvis/Friday/ and tell the user the result.

    Args:
        task_title: Title of the task Friday worked on.
        report: Friday's report text.
    """
    _save_to_obsidian(obsidian.save_friday_report, task_title, report)


def _run_friday_and_report(title: str) -> None:
    """Run Friday on a saved task, print the report and save it to Obsidian.

    Friday is read-only unless the user explicitly allows writes for this run;
    even then each change is limited to tasks/ and notes/ and needs approval
    (see jarvis.agent). Errors are reported, never raised.

    Args:
        title: Title of a task stored in the tasks folder.
    """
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


def run_friday_on_task() -> None:
    """Let the user pick a task, run Friday on it and save the report to Obsidian.

    Authentication uses the claude.ai login (see jarvis.agent).
    """
    titles = tasks.list_tasks(TASKS_FOLDER)
    if not titles:
        print("No tasks yet.")
        return
    title = _select_task(titles)
    if title is None:
        return
    _run_friday_and_report(title)


def _clean_title(raw: str) -> str:
    """Make a proposed task title safe to use as a file name.

    Characters not allowed in Windows file names become spaces, whitespace is
    collapsed, trailing dots and spaces are removed and the length is limited.

    Args:
        raw: Title proposed by Friday.

    Returns:
        The cleaned title; may be empty if nothing usable remains.
    """
    chars = (" " if ch in INVALID_TITLE_CHARS or ord(ch) < 32 else ch for ch in raw)
    cleaned = " ".join("".join(chars).split())
    return cleaned[:MAX_TITLE_LENGTH].rstrip(" .")


def _unique_title(title: str, existing: list[str]) -> str:
    """Return a title that does not clash with existing tasks.

    Comparison ignores case, as file names do on Windows. A clash gets a
    " (2)", " (3)", ... suffix, so an existing task is never overwritten.

    Args:
        title: Desired task title.
        existing: Titles of tasks that already exist.

    Returns:
        The title itself or the first free numbered variant.
    """
    taken = {name.casefold() for name in existing}
    candidate = title
    counter = 2
    while candidate.casefold() in taken:
        candidate = f"{title} ({counter})"
        counter += 1
    return candidate


def _draft_and_save(description: str) -> str | None:
    """Draft a task with Friday, show it and save it after the user approves.

    Friday (read-only) drafts the title and body; Jarvis cleans the title,
    avoids overwriting existing tasks and saves only after an explicit yes.
    Errors are reported, never raised.

    Args:
        description: One-line description of the task; must not be empty.

    Returns:
        Title of the saved task, or None if nothing was saved.
    """
    print("Friday is drafting the task ...")
    try:
        draft = agent.draft_task(description)
    # Any failure inside the SDK session must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: Friday failed ({error})")
        return None
    title = _clean_title(draft.title)
    if not title:
        print("Error: Friday returned an unusable task title")
        return None
    title = _unique_title(title, tasks.list_tasks(TASKS_FOLDER))
    print()
    print("=== Task draft ===")
    print(f"# {title}")
    print()
    print(draft.body)
    print()
    if not _ask_yes("Zapisać zadanie? (t/n): "):
        print("Task not saved.")
        return None
    try:
        path = tasks.create_task(title, draft.body, folder=TASKS_FOLDER)
    except (OSError, ValueError) as error:
        print(f"Error: could not save task ({error})")
        return None
    print(f"Task created: {path}")
    return title


def create_task_from_description() -> None:
    """Turn a one-line description into a task with Friday's help.

    Friday (read-only) drafts the title and body; Jarvis shows the draft and
    saves it to the tasks folder only after the user approves.
    """
    description = input("Opisz zadanie jednym zdaniem: ").strip()
    if not description:
        print("Error: task description is empty")
        return
    _draft_and_save(description)


def conversation_mode() -> None:
    """Chat loop: each sentence becomes a task that Friday drafts and then runs.

    Approving a draft ("t") both saves the task and starts Friday on it, after
    the usual question about write access. Errors are reported and the
    conversation continues. Typing "exit" or "koniec" returns to the menu.
    """
    print("Tryb rozmowy. Wpisz 'exit' lub 'koniec', aby wrócić do menu.")
    while True:
        description = input("Jarvis> ").strip()
        if description.lower() in CONVERSATION_EXIT_WORDS:
            print("Back to menu.")
            return
        if not description:
            print("Error: task description is empty")
            continue
        title = _draft_and_save(description)
        if title is not None:
            _run_friday_and_report(title)


def web_research() -> None:
    """Ask for a query, run the web research agent and save the result to Obsidian.

    The research agent has only web tools (see jarvis.research). The summary is
    always shown in the terminal; saving goes to <vault>/Jarvis/Research/ and a
    failed save is reported without losing the summary.
    """
    query = input("Zapytanie do researchu: ").strip()
    if not query:
        print("Error: research query is empty")
        return
    print("Research in progress ...")
    try:
        summary = research.run_research(query)
    # Any failure inside the SDK session must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: research failed ({error})")
        return
    print()
    print("=== Research ===")
    print(summary)
    print()
    title = _clean_title(query)
    if not title:
        print("Error: the query cannot be used as a file name; report not saved")
        return
    _save_to_obsidian(obsidian.save_research_report, title, f"# {query}\n\n{summary}")


ACTIONS: dict[str, Callable[[], None]] = {
    "1": add_note,
    "2": show_notes,
    "3": add_task,
    "4": show_tasks,
    "5": run_friday_on_task,
    "6": create_task_from_description,
    "7": conversation_mode,
    "8": web_research,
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
