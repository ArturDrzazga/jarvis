"""Basic terminal menu for Jarvis."""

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


def run() -> None:
    """Run the main menu loop until the user chooses to exit."""
    while True:
        show_menu()
        choice = get_choice()
        if choice == EXIT_CHOICE:
            break
        if choice in MENU_OPTIONS:
            print("Not implemented yet")
        else:
            print("Invalid choice")
