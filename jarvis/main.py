"""Entry point for Jarvis."""

import sys

from jarvis import cli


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
    """Configure the terminal and start the interactive menu."""
    _configure_utf8()
    cli.run()


if __name__ == "__main__":
    main()
