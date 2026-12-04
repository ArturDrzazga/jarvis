"""Tests for the jarvis.events module."""

from collections.abc import Iterator

import pytest

from jarvis import events
from jarvis.events import Event


@pytest.fixture(autouse=True)
def _no_listeners(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give every test an empty, private list of listeners."""
    monkeypatch.setattr(events, "_listeners", [])
    yield


def test_emit_reaches_listeners_in_order() -> None:
    received: list[str] = []
    events.subscribe(lambda event: received.append(f"a:{event.text}"))
    events.subscribe(lambda event: received.append(f"b:{event.text}"))
    events.emit(Event(events.AGENT_STARTED, "friday", "Friday pracuje"))
    assert received == ["a:Friday pracuje", "b:Friday pracuje"]


def test_unsubscribe_stops_delivery() -> None:
    received: list[Event] = []
    unsubscribe = events.subscribe(received.append)
    unsubscribe()
    unsubscribe()  # a second call is harmless
    events.emit(Event(events.AGENT_STARTED, "friday", "Friday pracuje"))
    assert received == []


def test_failing_listener_does_not_stop_others(capsys: pytest.CaptureFixture[str]) -> None:
    received: list[Event] = []

    def broken(event: Event) -> None:
        raise ValueError("display gone")

    events.subscribe(broken)
    events.subscribe(received.append)
    events.emit(Event(events.AGENT_STARTED, "research", "Research szuka"))
    assert len(received) == 1
    assert "event listener failed (display gone)" in capsys.readouterr().out


def test_emit_without_listeners_does_nothing() -> None:
    events.emit(Event(events.AGENT_STARTED, "friday", "Friday pracuje"))


def test_print_event_indents_tool_events(capsys: pytest.CaptureFixture[str]) -> None:
    events.print_event(Event(events.AGENT_STARTED, "research", "Research szuka"))
    events.print_event(Event(events.AGENT_TOOL, "research", "Research: WebSearch AI"))
    assert capsys.readouterr().out == "Research szuka\n  · Research: WebSearch AI\n"


def test_labels_and_started_texts() -> None:
    assert events.label("research") == "Research"
    assert events.label("mail") == "mail"
    assert events.started_text("friday") == "Friday pracuje"
    assert events.started_text("mail") == "mail pracuje"
