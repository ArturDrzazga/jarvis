"""Progress events of Jarvis agents: printed in the terminal today, shown in a HUD later."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

AGENT_STARTED = "agent_started"
AGENT_TOOL = "agent_tool"
AGENT_FINISHED = "agent_finished"
AGENT_FAILED = "agent_failed"

AGENT_LABELS = {
    "friday": "Friday",
    "draft": "Friday (szkic zadania)",
    "research": "Research",
    "summary": "Podsumowanie dnia",
    "jarvis": "Jarvis",
}
STARTED_TEXTS = {
    "friday": "Friday pracuje",
    "draft": "Friday przygotowuje szkic zadania",
    "research": "Research szuka",
    "summary": "Jarvis podsumowuje dzień",
    "jarvis": "Jarvis myśli",
}


@dataclass(frozen=True)
class Event:
    """One thing that happened in an agent session.

    Attributes:
        kind: AGENT_STARTED, AGENT_TOOL, AGENT_FINISHED or AGENT_FAILED.
        agent: Agent id: "friday", "draft", "research", "summary" or "jarvis".
        text: Short Polish description for people, e.g. "Friday pracuje".
        data: Machine-readable details (tool name and target, token usage).
    """

    kind: str
    agent: str
    text: str
    data: dict[str, Any] = field(default_factory=dict)


Listener = Callable[[Event], None]
_listeners: list[Listener] = []


def label(agent: str) -> str:
    """Return the display name of an agent id."""
    return AGENT_LABELS.get(agent, agent)


def started_text(agent: str) -> str:
    """Return the message shown when an agent starts working."""
    return STARTED_TEXTS.get(agent, f"{label(agent)} pracuje")


def subscribe(listener: Listener) -> Callable[[], None]:
    """Register a listener and return a function that removes it."""
    _listeners.append(listener)

    def unsubscribe() -> None:
        if listener in _listeners:
            _listeners.remove(listener)

    return unsubscribe


def emit(event: Event) -> None:
    """Send an event to every listener; a failing listener never stops agent work."""
    for listener in list(_listeners):
        try:
            listener(event)
        # A broken display or log must not interrupt an agent session.
        except Exception as error:  # noqa: BLE001
            print(f"Warning: event listener failed ({error})")


def print_event(event: Event) -> None:
    """Print an event in the terminal (the receiver used until the HUD exists)."""
    prefix = "  · " if event.kind == AGENT_TOOL else ""
    print(f"{prefix}{event.text}")
