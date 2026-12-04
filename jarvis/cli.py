"""Basic terminal menu for Jarvis."""

from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path

from jarvis import agent, events, notes, obsidian, research, retention, tasks
from jarvis.permissions import Decision, Status
from jarvis.research import ResearchResult
from jarvis.session_memory import SessionMemory

MENU_OPTIONS: dict[str, str] = {
    "1": "Dodaj notatkę",
    "2": "Pokaż notatki",
    "3": "Dodaj zadanie",
    "4": "Pokaż zadania",
    "5": "Uruchom Fridaya na zadaniu",
    "6": "Utwórz zadanie z opisu",
    "7": "Tryb rozmowy",
    "8": "Research w internecie",
    "9": "Jarvis (beta)",
    "10": "Wyjście",
}

EXIT_CHOICE = "10"
TASKS_FOLDER = "tasks"
YES_ANSWERS = ("t", "tak", "y", "yes")
CONVERSATION_EXIT_WORDS = ("exit", "koniec")
END_DAY_COMMAND = "/end-day"
RESEARCH_PREFIXES = ("szukaj:", "research:")
EXPAND_WORDS = ("rozwiń", "rozwin")
EXPAND_HINT = "Powiedz »rozwiń«, aby zobaczyć szczegóły."
INVALID_TITLE_CHARS = '<>:"/\\|?*'
MAX_TITLE_LENGTH = 60
MAX_LISTED_FILES = 20

# State of the current run: the daily note, the last research result and
# whether the retention cleanup was already offered.
_session: SessionMemory | None = None
_last_research: ResearchResult | None = None
_cleanup_offered = False


def _log(kind: str, text: str, details: str | None = None) -> None:
    """Add an entry to the daily note, if a session is active."""
    if _session is not None:
        _session.log(kind, text, details)


def _log_usage(event: events.Event) -> None:
    """Record the token usage of a finished agent session in the daily note."""
    if event.kind == events.AGENT_FINISHED:
        _log("tokeny", event.text)


def _answer_word(value: bool) -> str:
    """Return the Polish word for a yes/no decision."""
    return "tak" if value else "nie"


def show_menu() -> None:
    """Print the main menu to the terminal."""
    print()
    for key, label in MENU_OPTIONS.items():
        print(f"{key}. {label}")
    print(f"{END_DAY_COMMAND} = zamknięcie dnia (podsumowanie dnia)")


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
    _log("zadanie", f"Utworzono zadanie „{title}” ręcznie ({path})")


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


def _approve_and_log(decision: Decision, agent_name: str = "Friday") -> bool:
    """Ask the user to approve one of an agent's actions and record the decision.

    Args:
        decision: Policy decision for a change or command that needs approval.
        agent_name: Who asks, as shown in the daily note.

    Returns:
        True if the user approved the action.
    """
    approved = agent.ask_in_terminal(decision)
    verdict = "zatwierdzono" if approved else "odrzucono"
    _log("decyzja", f"{agent_name}: {decision.action} — {decision.target}: {verdict}")
    return approved


def _notify_and_log(decision: Decision, agent_name: str = "Friday") -> None:
    """Show an automatic write or a blocked action and record it in the daily note.

    Automatic reads and the agent's own tools are neither shown nor recorded.

    Args:
        decision: Policy decision for one of the agent's tool calls.
        agent_name: Whose call it is, as shown in the daily note.
    """
    agent.print_notice(decision)
    if decision.status is Status.BLOCKED:
        _log(agent_name, f"Zablokowano: {decision.action} — {decision.target} ({decision.reason})")
    elif decision.tool_name not in ("Read", "Glob", "Grep") and not decision.tool_name.startswith("mcp__"):
        _log(agent_name, f"Automatycznie: {decision.action} — {decision.target}")


def _save_to_obsidian(
    save: Callable[[str, str], str], title: str, content: str
) -> str | None:
    """Save a report with the given Obsidian function and tell the user the result.

    A failed save is reported to the user but never raised, so the menu
    keeps running and the report already shown stays visible.

    Args:
        save: Function from jarvis.obsidian taking (title, content) and returning a path.
        title: Title used in the file name.
        content: Report text.

    Returns:
        Path to the saved file, or None if it was not saved.
    """
    try:
        path = save(title, content)
    except obsidian.VaultConfigError as error:
        print(f"Error: {error}; report not saved")
        return None
    except (OSError, ValueError) as error:
        print(f"Error: could not save report to Obsidian ({error})")
        return None
    print(f"Report saved to Obsidian: {path}")
    return path


def _save_report(task_title: str, report: str) -> str | None:
    """Save Friday's report to <vault>/Jarvis/Friday/ and tell the user the result.

    Args:
        task_title: Title of the task Friday worked on.
        report: Friday's report text.

    Returns:
        Path to the saved file, or None if it was not saved.
    """
    return _save_to_obsidian(obsidian.save_friday_report, task_title, report)


def ask_friday_write(title: str) -> bool:
    """Ask whether Friday may write files while working on a task, and log the answer.

    Args:
        title: Title of the task Friday is about to work on.

    Returns:
        True only for an explicit yes; any other answer keeps Friday read-only.
    """
    allow_write = _ask_allow_write()
    _log("decyzja", f"Zapis plików przez Fridaya przy zadaniu „{title}”: {_answer_word(allow_write)}")
    return allow_write


def friday_on_task(title: str, allow_write: bool) -> tuple[str, str | None]:
    """Run Friday on a saved task, save the report to Obsidian and log the run.

    The write mode must already be decided by the user (see ask_friday_write).
    In write mode the permission policy applies (see jarvis.permissions):
    tasks/ and notes/ automatically, other files and every command after
    approval, secrets, outside the repository and push never.

    Args:
        title: Title of a task stored in the tasks folder.
        allow_write: Whether the user enabled write mode for this run.

    Returns:
        Friday's report and the path of its Obsidian copy (None if not saved).

    Raises:
        Exception: Any failure of Friday's session, after it is logged.
    """
    if allow_write:
        print(
            "Write mode on: tasks/ and notes/ automatically; other files and every "
            "command need your approval; secrets and push are always blocked."
        )
    task_path = str(Path(TASKS_FOLDER) / f"{title}{notes.NOTE_EXTENSION}")
    try:
        report = agent.run_friday(
            task_path, allow_write=allow_write, approve=_approve_and_log, notify=_notify_and_log
        )
    except Exception as error:
        _log("Friday", f"Błąd przy zadaniu „{title}”: {error}")
        raise
    path = _save_report(title, report)
    _log("Friday", f"Wykonano zadanie „{title}”; raport: {path or 'tylko w terminalu'}")
    return report, path


def _run_friday_and_report(title: str) -> None:
    """Ask about write mode, run Friday on a saved task and print the report.

    The report is also saved to Obsidian (see friday_on_task). Errors are
    reported, never raised.

    Args:
        title: Title of a task stored in the tasks folder.
    """
    allow_write = ask_friday_write(title)
    try:
        report, _path = friday_on_task(title, allow_write)
    # Any failure inside the SDK session must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: Friday failed ({error})")
        return
    print()
    print("=== Friday's report ===")
    print(report)
    print()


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


def draft_and_save(description: str) -> str | None:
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
        _log("zadanie", f"Błąd przy szkicu zadania: {error}")
        return None
    title = _clean_title(draft.title)
    if not title:
        print("Error: Friday returned an unusable task title")
        _log("zadanie", "Szkic odrzucony: nieużywalny tytuł")
        return None
    title = _unique_title(title, tasks.list_tasks(TASKS_FOLDER))
    print()
    print("=== Task draft ===")
    print(f"# {title}")
    print()
    print(draft.body)
    print()
    approved = _ask_yes("Zapisać zadanie? (t/n): ")
    _log("decyzja", f"Zapisać zadanie „{title}”: {_answer_word(approved)}")
    if not approved:
        print("Task not saved.")
        return None
    try:
        path = tasks.create_task(title, draft.body, folder=TASKS_FOLDER)
    except (OSError, ValueError) as error:
        print(f"Error: could not save task ({error})")
        _log("zadanie", f"Błąd zapisu zadania „{title}”: {error}")
        return None
    print(f"Task created: {path}")
    _log("zadanie", f"Utworzono zadanie „{title}” ({path})")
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
    draft_and_save(description)


def research_and_save(query: str) -> tuple[ResearchResult, str | None]:
    """Run web research, save the full report to Obsidian and log the digest.

    The full report goes to <vault>/Jarvis/Research/; without a vault it stays
    available for "rozwiń" during this run.

    Args:
        query: Research question; must not be empty.

    Returns:
        The research result and the path of its Obsidian copy (None if not saved).

    Raises:
        Exception: Any failure of the research session, after it is logged.
    """
    global _last_research
    try:
        result = research.run_research(query)
    except Exception as error:
        _log("research", f"„{query}”: błąd ({error})")
        raise
    _last_research = result
    title = _clean_title(query)
    path: str | None = None
    if title:
        path = _save_to_obsidian(obsidian.save_research_report, title, result.obsidian_note())
    else:
        print("Error: the query cannot be used as a file name; report not saved")
    _log(
        "research",
        f"„{query}” — pełny raport: {path or 'niezapisany (tylko w tej sesji)'}",
        details=result.digest(),
    )
    return result, path


def _research(query: str) -> ResearchResult | None:
    """Run web research (see research_and_save) and show the digest.

    Errors are reported, never raised.

    Args:
        query: Research question; must not be empty.

    Returns:
        The research result, or None if the research failed.
    """
    try:
        result, _path = research_and_save(query)
    # Any failure inside the SDK session must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: research failed ({error})")
        return None
    print()
    print("=== Research digest ===")
    print(result.digest())
    print()
    return result


def _expand(result: ResearchResult) -> None:
    """Show one section of a full research report, chosen by number.

    Args:
        result: Research result whose full report should be expanded.
    """
    sections = result.sections()
    for number, (title, _) in enumerate(sections, start=1):
        print(f"{number}. {title}")
    answer = input("Section number: ").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(sections):
        print("Invalid section number")
        return
    title, body = sections[int(answer) - 1]
    print()
    print(f"## {title}")
    print()
    print(body)
    _log("research", f"Rozwinięto sekcję „{title}” raportu „{result.query}”")


def _is_expand(text: str) -> bool:
    """Return True if the text asks to expand the last research."""
    return text.strip().lower() in EXPAND_WORDS


def web_research() -> None:
    """Ask for a query, show the research digest and offer to expand the full report.

    The research agent has only web tools (see jarvis.research). The full
    report is saved to <vault>/Jarvis/Research/; the user sees the digest and
    can say "rozwiń" (repeatedly) to read one section at a time.
    """
    query = input("Zapytanie do researchu: ").strip()
    if not query:
        print("Error: research query is empty")
        return
    result = _research(query)
    if result is None:
        return
    while True:
        answer = input(f"{EXPAND_HINT} (Enter = powrót do menu): ")
        if not _is_expand(answer):
            return
        _expand(result)


def _research_query(text: str) -> str | None:
    """Return the research query if the text starts with a research prefix."""
    lowered = text.lower()
    for prefix in RESEARCH_PREFIXES:
        if lowered.startswith(prefix):
            return text[len(prefix):].strip()
    return None


def end_day() -> None:
    """Close the working day: write the "## Podsumowanie dnia" section of today's note.

    The summary covers all entries of the day (every Jarvis run), replaces any
    earlier summary and is written only here, never automatically on exit.
    Without OBSIDIAN_VAULT_PATH the daily note is not available.
    """
    if _session is None:
        print("Error: no daily note in this run")
        return
    note = _session.today_note_path()
    if note is None:
        print("Daily note not available: OBSIDIAN_VAULT_PATH is not set or the vault is missing.")
        return
    if not note.exists():
        print("No entries today — nothing to summarize.")
        return
    _log("dzień", f"Zamknięcie dnia ({END_DAY_COMMAND})")
    print("Summarizing the day ...")
    path = _session.write_day_summary()
    if path is None:
        print("Error: daily summary not written")
        return
    print(f"Daily summary updated: {path}")


def _cleanup_at_session_end() -> None:
    """Offer the retention cleanup once per run, at the end of a session.

    Runs when leaving conversation mode or Jarvis, whichever comes first; it
    never writes the day summary.
    """
    global _cleanup_offered
    if _session is None or _cleanup_offered:
        return
    _cleanup_offered = True
    offer_cleanup(_session)


def offer_cleanup(session: SessionMemory, today: date | None = None) -> None:
    """Find Jarvis files older than RETENTION_DAYS and delete them after approval.

    Lists the old files and asks "Usunąć? (t/n)". Nothing is deleted without
    an explicit yes. The decision and the result are recorded in the daily note.
    Without OBSIDIAN_VAULT_PATH only notes/ is checked, with a message.

    Args:
        session: Daily note to record the decision in.
        today: The current date; defaults to today.
    """
    days = retention.retention_days()
    scan = retention.find_old_files(today or date.today(), days)
    if scan.vault_skipped:
        print(f"Retention: {scan.vault_skipped}; Obsidian reports not checked.")
    if not scan.files:
        return
    count = len(scan.files)
    print(f"Znaleziono {count} plików starszych niż {days} dni:")
    for path in scan.files[:MAX_LISTED_FILES]:
        print(f"- {path}")
    if count > MAX_LISTED_FILES:
        print(f"... i {count - MAX_LISTED_FILES} więcej")
    approved = _ask_yes("Usunąć? (t/n): ")
    session.log("decyzja", f"Usunięcie {count} plików starszych niż {days} dni: {_answer_word(approved)}")
    if not approved:
        print("Nothing deleted.")
        return
    session.log("retencja", f"Usunięto {count} plików starszych niż {days} dni.")
    deleted, errors = retention.delete_files(scan.files)
    print(f"Deleted {deleted} files.")
    if errors:
        for message in errors:
            print(f"Error: could not delete {message}")
        session.log("retencja", f"Nie udało się usunąć {len(errors)} z {count} plików.")


def conversation_mode() -> None:
    """Chat loop for tasks and research.

    - "szukaj: ..." or "research: ..." runs web research and shows a digest;
      "rozwiń" then shows one section of the last research report.
    - Any other sentence becomes a task: Friday drafts it, and approving the
      draft ("t") both saves the task and starts Friday on it, after the usual
      question about write access.
    - "/end-day" writes the day summary.
    - "exit" or "koniec" returns to the menu; the retention cleanup is offered
      then (once per run). The day summary is not written on exit.

    Every interaction is recorded in the daily note. Errors are reported and
    the conversation continues.
    """
    print("Tryb rozmowy. 'szukaj: ...' = research, 'rozwiń' = szczegóły ostatniego researchu,")
    print("inne zdanie = zadanie dla Fridaya, '/end-day' = zamknięcie dnia,")
    print("'exit' lub 'koniec' = powrót do menu.")
    while True:
        text = input("Jarvis> ").strip()
        if text.lower() in CONVERSATION_EXIT_WORDS:
            print("Back to menu.")
            if _session is not None and _session.entries:
                _log("rozmowa", "Koniec trybu rozmowy")
            _cleanup_at_session_end()
            return
        if not text:
            print("Error: task description is empty")
            continue
        if text.lower() == END_DAY_COMMAND:
            end_day()
            continue
        if _is_expand(text):
            if _last_research is None:
                print("Nothing to expand yet — start with 'szukaj: ...'.")
            else:
                _expand(_last_research)
            continue
        query = _research_query(text)
        if query is not None:
            if not query:
                print("Error: research query is empty")
                continue
            _log("rozmowa", f"Użytkownik: {text}")
            if _research(query) is not None:
                print(EXPAND_HINT)
            continue
        _log("rozmowa", f"Użytkownik: {text}")
        title = draft_and_save(text)
        if title is not None:
            _run_friday_and_report(title)


def jarvis_beta() -> None:
    """Talk to Jarvis, who delegates work to Friday and Research (beta).

    Asks first whether Jarvis may write automatically in tasks/, notes/ and
    Jarvis/ in Obsidian for this session; without "t" every write and command
    needs approval. Leaving the conversation offers the retention cleanup, as
    in conversation mode. Errors are reported and the menu keeps running.
    """
    # Imported here: jarvis.beta uses jarvis.tools, which imports this module.
    from jarvis import beta

    try:
        agent.ensure_subscription_auth()
    except RuntimeError as error:
        print(f"Error: {error}")
        return
    auto_writes = _ask_yes("Pozwolić Jarvisowi na automatyczny zapis w tasks/, notes/ i Jarvis/ w Obsidianie? (t/n): ")
    _log("decyzja", f"Automatyczny zapis Jarvisa (beta): {_answer_word(auto_writes)}")
    print("Jarvis (beta). 'exit' lub 'koniec' = powrót do menu, '/end-day' = zamknięcie dnia.")
    try:
        beta.run(
            auto_writes,
            partial(_approve_and_log, agent_name="Jarvis"),
            partial(_notify_and_log, agent_name="Jarvis"),
            _log,
            end_day,
        )
    # Any failure of the SDK session (e.g. the CLI cannot start) must not crash the menu loop.
    except Exception as error:  # noqa: BLE001
        print(f"Error: Jarvis (beta) failed ({error})")
        _log("rozmowa", f"Błąd trybu Jarvis (beta): {error}")
    _cleanup_at_session_end()


ACTIONS: dict[str, Callable[[], None]] = {
    "1": add_note,
    "2": show_notes,
    "3": add_task,
    "4": show_tasks,
    "5": run_friday_on_task,
    "6": create_task_from_description,
    "7": conversation_mode,
    "8": web_research,
    "9": jarvis_beta,
}


def run(session: SessionMemory | None = None) -> None:
    """Run the main menu loop until the user chooses to exit.

    "/end-day" at the menu prompt writes the day summary. Choosing exit offers
    the retention cleanup (unless it was already offered when leaving
    conversation mode); the day summary is not written on exit.

    Args:
        session: Daily note to record events in; None records nothing and
            skips the cleanup.
    """
    global _session, _last_research, _cleanup_offered
    _session = session
    _last_research = None
    _cleanup_offered = False
    stop_printing = events.subscribe(events.print_event)
    stop_usage_log = events.subscribe(_log_usage)
    try:
        while True:
            show_menu()
            choice = get_choice()
            if choice == EXIT_CHOICE:
                _cleanup_at_session_end()
                break
            if choice.lower() == END_DAY_COMMAND:
                end_day()
                continue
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
    finally:
        stop_usage_log()
        stop_printing()
        _session = None
        _last_research = None
        _cleanup_offered = False
