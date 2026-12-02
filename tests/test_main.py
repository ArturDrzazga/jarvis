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
    """Make main() use a FakeSession and skip the real retention cleanup."""
    fake = FakeSession()
    monkeypatch.setattr(main_module, "SessionMemory", lambda: fake)
    monkeypatch.setattr(main_module.cli, "offer_cleanup", lambda current: None)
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
    assert "Daily note:" in capsys.readouterr().out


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


def test_main_offers_cleanup_before_the_menu(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> None:
    order: list[str] = []
    monkeypatch.setattr(main_module.cli, "offer_cleanup", lambda current: order.append("cleanup"))
    monkeypatch.setattr(main_module.cli, "run", lambda current: order.append("menu"))
    main_module.main()
    assert order == ["cleanup", "menu"]


def test_main_writes_summary_after_ctrl_c_during_cleanup(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> None:
    def interrupted(current: object) -> None:
        session.entries.append("event")
        raise KeyboardInterrupt

    monkeypatch.setattr(main_module.cli, "offer_cleanup", interrupted)
    main_module.main()
    assert session.summaries == 1
