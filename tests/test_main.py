"""Tests for the jarvis.main entry point (CLI and session are faked)."""

from pathlib import Path

import pytest

from jarvis import main as main_module


class FakeSession:
    """Stand-in for SessionMemory that records summary requests."""

    def __init__(self) -> None:
        self.entries: list[str] = []
        self.summaries = 0

    def write_summary(self) -> Path | None:
        self.summaries += 1
        return Path("notes/session.md")


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Make main() use a FakeSession."""
    fake = FakeSession()
    monkeypatch.setattr(main_module, "SessionMemory", lambda: fake)
    return fake


def test_main_passes_session_to_cli_and_writes_summary(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession, capsys: pytest.CaptureFixture[str]
) -> None:
    received: list[object] = []

    def fake_run(current: object) -> None:
        received.append(current)
        session.entries.append("event")

    monkeypatch.setattr(main_module.cli, "run", fake_run)
    main_module.main()
    assert received == [session]
    assert session.summaries == 1
    assert "Session note:" in capsys.readouterr().out


def test_main_without_events_writes_no_summary(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> None:
    monkeypatch.setattr(main_module.cli, "run", lambda current: None)
    main_module.main()
    assert session.summaries == 0


def test_main_writes_summary_after_ctrl_c(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted(current: object) -> None:
        session.entries.append("event")
        raise KeyboardInterrupt

    monkeypatch.setattr(main_module.cli, "run", interrupted)
    main_module.main()
    assert session.summaries == 1
    assert "Interrupted." in capsys.readouterr().out
