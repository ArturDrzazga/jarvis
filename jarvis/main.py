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
    """Configure the terminal, run the menu and close the session note.

    The session note is created only when something happens; at the end
    (also after Ctrl+C) its summary section is updated.
    """
    _configure_utf8()
    session = SessionMemory()
    try:
        cli.run(session)
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        if session.entries:
            print("Updating session summary ...")
            path = session.write_summary()
            if path is not None:
                print(f"Session note: {path}")


if __name__ == "__main__":
    main()
