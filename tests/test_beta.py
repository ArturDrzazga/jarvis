"""Tests for the jarvis.beta module (Jarvis conversation; fake SDK client, no real sessions)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, ToolUseBlock

from jarvis import beta, events, obsidian, tools
from jarvis.events import Event


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No real vault and a private list of event listeners."""
    monkeypatch.delenv(obsidian.VAULT_ENV_VARIABLE, raising=False)
    monkeypatch.setattr(events, "_listeners", [])
    yield


def _result(is_error: bool = False) -> ResultMessage:
    return ResultMessage(
        subtype="error_during_execution" if is_error else "success",
        duration_ms=1500,
        duration_api_ms=1000,
        is_error=is_error,
        num_turns=2,
        session_id="test-session",
        usage={"input_tokens": 10, "output_tokens": 5},
    )


class FakeClient:
    """Stands in for ClaudeSDKClient: replays one scripted list of messages per query."""

    instances: list["FakeClient"] = []
    turns: list[list[Any]] = []

    def __init__(self, options: Any = None) -> None:
        self.options = options
        self.queries: list[str] = []
        self.closed = False
        FakeClient.instances.append(self)

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        self.closed = True
        return False

    async def query(self, prompt: str) -> None:
        self.queries.append(prompt)

    async def receive_response(self) -> AsyncIterator[Any]:
        for message in FakeClient.turns.pop(0):
            if isinstance(message, Exception):
                raise message
            yield message


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> type[FakeClient]:
    """Replace ClaudeSDKClient in jarvis.beta with FakeClient."""
    FakeClient.instances = []
    FakeClient.turns = []
    monkeypatch.setattr(beta, "ClaudeSDKClient", FakeClient)
    return FakeClient


def _feed_input(monkeypatch: pytest.MonkeyPatch, *values: str) -> None:
    answers = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))


class Recorder:
    """Collects daily-note entries and end-of-day calls."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str | None]] = []
        self.end_day_calls = 0

    def log(self, kind: str, text: str, details: str | None = None) -> None:
        self.entries.append((kind, text, details))

    def end_day(self) -> None:
        self.end_day_calls += 1


def _converse(recorder: Recorder) -> None:
    asyncio.run(beta.converse(None, recorder.log, recorder.end_day))  # type: ignore[arg-type]


# --- options and prompt ----------------------------------------------------------------


def _options(auto_writes: bool = True) -> Any:
    return beta.build_options(auto_writes, approve=lambda decision: False, notify=lambda decision: None)


def test_build_options_configures_jarvis_session() -> None:
    options = _options()
    assert options.setting_sources == []
    assert options.tools == ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]
    assert set(options.mcp_servers) == {"jarvis"}
    assert options.allowed_tools == list(tools.QUALIFIED_TOOL_NAMES)
    assert options.permission_mode == "default"
    assert options.env == {"MCP_TOOL_TIMEOUT": "1800000", "ENABLE_TOOL_SEARCH": "false"}
    assert options.can_use_tool is not None
    assert len(options.hooks["PreToolUse"]) == 1
    assert options.cwd == beta.agent.REPO_ROOT


def test_prompt_contains_rules_and_vault_folder(tmp_path: Path) -> None:
    prompt = beta.build_prompt(tmp_path)
    rules = beta.RULES_FILE.read_text(encoding="utf-8").strip()
    assert prompt.startswith(beta.JARVIS_PROMPT)
    assert rules in prompt
    assert str(tmp_path / "Jarvis") in prompt


def test_prompt_without_vault() -> None:
    assert "There is no Obsidian vault in this session" in beta.build_prompt(None)


def test_options_use_vault_when_configured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(obsidian.VAULT_ENV_VARIABLE, str(tmp_path))
    assert beta.vault_or_none() == tmp_path
    assert str(tmp_path / "Jarvis") in _options().system_prompt


async def _policy(options: Any, tool_name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    hook = options.hooks["PreToolUse"][0].hooks[0]
    return await hook({"tool_name": tool_name, "tool_input": tool_input}, None, None)


def test_options_apply_jarvis_policy() -> None:
    options = _options()
    assert asyncio.run(_policy(options, "mcp__jarvis__run_research", {"query": "x"})) == {}
    push = asyncio.run(_policy(options, "Bash", {"command": "git push"}))
    assert push["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "Jarvis nigdy nie wykonuje pusha" in push["hookSpecificOutput"]["permissionDecisionReason"]


# --- conversation ----------------------------------------------------------------------


def test_turn_prints_reply_logs_and_emits_events(
    monkeypatch: pytest.MonkeyPatch, client: type[FakeClient], capsys: pytest.CaptureFixture[str]
) -> None:
    received: list[Event] = []
    events.subscribe(received.append)
    client.turns = [[
        AssistantMessage(
            content=[ToolUseBlock(id="t1", name="mcp__jarvis__run_research", input={"query": "AI"})],
            model="test-model",
        ),
        AssistantMessage(content=[TextBlock(text="Oto digest.")], model="test-model"),
        _result(),
    ]]
    _feed_input(monkeypatch, "Co nowego w AI?", "koniec")
    recorder = Recorder()
    _converse(recorder)
    assert client.instances[0].queries == ["Co nowego w AI?"]
    assert client.instances[0].closed
    assert "Jarvis: Oto digest." in capsys.readouterr().out
    assert [event.kind for event in received] == [
        events.AGENT_STARTED,
        events.AGENT_TOOL,
        events.AGENT_FINISHED,
    ]
    assert received[0].text == "Jarvis myśli"
    assert received[1].text == "Jarvis: mcp__jarvis__run_research AI"
    assert received[2].data["input_tokens"] == 10
    assert recorder.entries == [
        ("rozmowa", "Użytkownik: Co nowego w AI?", None),
        ("rozmowa", "Jarvis: Oto digest.", None),
        ("rozmowa", "Koniec rozmowy z Jarvisem (beta)", None),
    ]


def test_long_reply_is_previewed_in_the_note(monkeypatch: pytest.MonkeyPatch, client: type[FakeClient]) -> None:
    reply = "słowo " * 100
    client.turns = [[AssistantMessage(content=[TextBlock(text=reply)], model="m"), _result()]]
    _feed_input(monkeypatch, "Opowiedz", "exit")
    recorder = Recorder()
    _converse(recorder)
    kind, text, details = recorder.entries[1]
    assert len(text) == len("Jarvis: ") + beta.LOG_PREVIEW_CHARS
    assert text.endswith("…")
    assert details == reply.strip()


def test_failed_turn_does_not_end_conversation(
    monkeypatch: pytest.MonkeyPatch, client: type[FakeClient], capsys: pytest.CaptureFixture[str]
) -> None:
    received: list[Event] = []
    events.subscribe(received.append)
    client.turns = [[_result(is_error=True)], [AssistantMessage(content=[TextBlock(text="OK")], model="m"), _result()]]
    _feed_input(monkeypatch, "pierwsze", "drugie", "koniec")
    recorder = Recorder()
    _converse(recorder)
    assert "Error: Jarvis failed (Jarvis finished the turn with an error: error_during_execution)" in capsys.readouterr().out
    assert events.AGENT_FAILED in [event.kind for event in received]
    assert client.instances[0].queries == ["pierwsze", "drugie"]
    assert ("rozmowa", "Jarvis: OK", None) in recorder.entries


def test_end_day_and_empty_input(monkeypatch: pytest.MonkeyPatch, client: type[FakeClient]) -> None:
    _feed_input(monkeypatch, "  ", "/END-DAY", "koniec")
    recorder = Recorder()
    _converse(recorder)
    assert recorder.end_day_calls == 1
    assert client.instances[0].queries == []
    assert recorder.entries == [("rozmowa", "Koniec rozmowy z Jarvisem (beta)", None)]


def test_run_builds_options_and_converses(monkeypatch: pytest.MonkeyPatch, client: type[FakeClient]) -> None:
    _feed_input(monkeypatch, "exit")
    recorder = Recorder()
    beta.run(False, lambda decision: False, lambda decision: None, recorder.log, recorder.end_day)
    assert client.instances[0].options.env["ENABLE_TOOL_SEARCH"] == "false"
