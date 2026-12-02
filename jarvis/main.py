"""Entry point for Jarvis."""

import sys

from jarvis import cli
from jarvis.session_memory import SessionMemory


def _configure_utf8() -> None:
    """Switch stdin, stdout and stderr to UTF-8 when the streams support it."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def main() -> None:
    """Configure the terminal and run the menu with today's daily note.

    The daily note lives in <vault>/Jarvis/Dziennik/; without OBSIDIAN_VAULT_PATH
    it is disabled and a message says so once, at startup. The retention
    cleanup runs at the end of the session and the day summary only on
    /end-day (both handled in jarvis.cli). Ctrl+C stops Jarvis without either;
    entries logged so far are already in the daily note.
    """
    _configure_utf8()
    session = SessionMemory()
    session.is_enabled()  # shows the "daily note disabled" message once, up front
    try:
        cli.run(session)
    except KeyboardInterrupt:
        print("\nInterrupted.")


if __name__ == "__main__":
    main()
