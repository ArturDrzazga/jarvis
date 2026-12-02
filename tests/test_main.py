"""Tests for the jarvis.main entry point (CLI and session are faked)."""

import pytest

from jarvis import main as main_module


class FakeSession:
    """Stand-in for SessionMemory that fails if a day summary is requested."""

    def __init__(self) -> None:
        self.checked = False

    def is_enabled(self) -> bool:
        self.checked = True
        return True

    def write_day_summary(self) -> None:
        raise AssertionError("main() must not write the day summary")


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Make main() use a FakeSession and fail on any direct cleanup call."""
    fake = FakeSession()
    monkeypatch.setattr(main_module, "SessionMemory", lambda: fake)

    def no_cleanup(*_args: object) -> None:
        raise AssertionError("main() must not run the cleanup itself")

    monkeypatch.setattr(main_module.cli, "offer_cleanup", no_cleanup)
    return fake


def test_main_passes_session_to_cli(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> None:
    received: list[object] = []
    monkeypatch.setattr(main_module.cli, "run", received.append)
    main_module.main()
    assert received == [session]
    assert session.checked


def test_main_handles_ctrl_c_without_summary_or_cleanup(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted(current: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(main_module.cli, "run", interrupted)
    main_module.main()
    assert "Interrupted." in capsys.readouterr().out
