"""Tests for the jarvis.agent module (no real Friday sessions)."""

import asyncio
import inspect
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolPermissionContext,
    ToolUseBlock,
)

from jarvis import agent, events, permissions
from jarvis.agent import (
    TaskDraft,
    draft_task,
    make_permission_handler,
    make_policy_hook,
    run_friday,
)
from jarvis.permissions import Decision, Status


def _result(text: str) -> ResultMessage:
    """Build a successful ResultMessage with the given report text."""
    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id="test-session",
        result=text,
    )


@pytest.fixture
def task(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Create a task file and clear API credentials from the environment."""
    for name in agent.API_KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "task.md"
    path.write_text("# task", encoding="utf-8")
    return path


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Replace query() with a fake that records its arguments."""
    calls: list[dict[str, Any]] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        calls.append({"prompt": prompt, "options": options})
        yield _result("Mocked Friday report")

    monkeypatch.setattr(agent, "query", fake_query)
    return calls


class Approver:
    """Fake approval function that records decisions and returns a fixed answer."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.calls: list[Decision] = []

    def __call__(self, decision: Decision) -> bool:
        self.calls.append(decision)
        return self.answer


def _handle(
    approver: Approver,
    tool_name: str,
    tool_input: dict[str, Any],
    allow_write: bool = True,
    notices: list[Decision] | None = None,
) -> Any:
    """Run the permission handler once and return its result."""
    sink = notices if notices is not None else []
    handler = make_permission_handler(approver, allow_write, sink.append)
    return asyncio.run(handler(tool_name, tool_input, ToolPermissionContext()))


def _hook(tool_name: str, tool_input: dict[str, Any], allow_write: bool = True) -> dict[str, Any]:
    """Run the PreToolUse policy hook once and return its output."""
    hook = make_policy_hook(allow_write, lambda decision: None)
    data = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input}
    return asyncio.run(hook(data, "id", {}))


def _verdict(output: dict[str, Any]) -> str | None:
    """Return the permission decision of a hook output, or None for no decision."""
    return output.get("hookSpecificOutput", {}).get("permissionDecision")


# --- run_friday -------------------------------------------------------------------


def test_run_friday_signature() -> None:
    signature = inspect.signature(run_friday)
    assert list(signature.parameters) == ["task_path", "allow_write", "approve", "notify"]
    assert signature.parameters["task_path"].annotation is str
    assert signature.parameters["allow_write"].default is False
    assert signature.return_annotation is str


def test_run_friday_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        run_friday(str(tmp_path / "missing.md"))


def test_run_friday_rejects_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    task = tmp_path / "task.md"
    task.write_text("# task", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        run_friday(str(task))


def test_friday_prompt_has_no_frontmatter() -> None:
    prompt = agent._load_friday_prompt()
    assert prompt.startswith("Jesteś Friday")
    assert "name: friday" not in prompt


def test_run_friday_returns_report_from_query(
    task: Path, captured: list[dict[str, Any]]
) -> None:
    assert run_friday(str(task)) == "Mocked Friday report"
    assert len(captured) == 1
    assert str(task.resolve()) in captured[0]["prompt"]


def test_run_friday_is_read_only_by_default(
    task: Path, captured: list[dict[str, Any]]
) -> None:
    run_friday(str(task))
    options = captured[0]["options"]
    assert options.tools == ["Read", "Glob", "Grep"]
    assert options.allowed_tools == []
    assert options.can_use_tool is not None
    assert "PreToolUse" in options.hooks


def test_run_friday_write_mode_adds_write_edit_and_bash(
    task: Path, captured: list[dict[str, Any]]
) -> None:
    run_friday(str(task), allow_write=True, approve=Approver(False))
    options = captured[0]["options"]
    assert options.tools == ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]
    # Nothing is pre-allowed: every call passes the policy hook and handler.
    assert options.allowed_tools == []
    assert options.permission_mode == "default"
    matcher = options.hooks["PreToolUse"][0]
    assert matcher.matcher is None
    assert matcher.on_failure == "block"
    prompt = captured[0]["prompt"]
    assert "tasks/ and notes/" in prompt
    assert "never git push" in prompt


def test_session_can_read_its_own_task_file_outside_the_repo(
    monkeypatch: pytest.MonkeyPatch, task: Path
) -> None:
    results: list[Any] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        results.append(await options.can_use_tool("Read", {"file_path": str(task)}, ToolPermissionContext()))
        results.append(await options.can_use_tool(
            "Read", {"file_path": str(task.parent / "other.md")}, ToolPermissionContext()
        ))
        yield _result("done")

    monkeypatch.setattr(agent, "query", fake_query)
    run_friday(str(task), notify=lambda decision: None)
    assert isinstance(results[0], PermissionResultAllow)
    assert isinstance(results[1], PermissionResultDeny)


# --- required scenarios -------------------------------------------------------------


@pytest.mark.parametrize("file_path", ["tasks/plan.md", "notes/sub/idea.md"])
def test_write_in_tasks_and_notes_needs_no_approval(file_path: str) -> None:
    approver = Approver(False)
    notices: list[Decision] = []
    result = _handle(approver, "Write", {"file_path": file_path, "content": "x"}, notices=notices)
    assert isinstance(result, PermissionResultAllow)
    assert approver.calls == []
    assert notices[0].status is Status.AUTOMATIC


@pytest.mark.parametrize("file_path", ["jarvis/agent.py", "docs/PROJECT_NOTES.md", "requirements.txt"])
def test_write_in_code_needs_approval(file_path: str) -> None:
    rejecting = Approver(False)
    result = _handle(rejecting, "Edit", {"file_path": file_path, "old_string": "a", "new_string": "b"})
    assert isinstance(result, PermissionResultDeny)
    assert "rejected" in result.message
    assert rejecting.calls[0].status is Status.NEEDS_APPROVAL
    accepting = Approver(True)
    result = _handle(accepting, "Edit", {"file_path": file_path, "old_string": "a", "new_string": "b"})
    assert isinstance(result, PermissionResultAllow)
    assert len(accepting.calls) == 1


@pytest.mark.parametrize("command", ["rm tasks/old.md", "git rm notes/x.md", "del tasks\\old.md"])
def test_deleting_a_file_needs_approval(command: str) -> None:
    approver = Approver(False)
    result = _handle(approver, "Bash", {"command": command, "description": "Usuwam stary plik"})
    assert isinstance(result, PermissionResultDeny)
    decision = approver.calls[0]
    assert decision.category == "usuwanie"
    assert decision.description == "Usuwam stary plik"
    assert "Status: wymaga zatwierdzenia" in decision.message()


@pytest.mark.parametrize(("tool_name", "tool_input"), [
    ("Read", {"file_path": ".env"}),
    ("Read", {"file_path": "config/.env.local"}),
    ("Write", {"file_path": ".env", "content": "KEY=1"}),
    ("Edit", {"file_path": ".env", "old_string": "a", "new_string": "b"}),
    ("Grep", {"pattern": "KEY", "path": ".env"}),
    ("Glob", {"pattern": "**/.env"}),
    ("Bash", {"command": "cat .env"}),
])
def test_env_is_blocked_even_with_approval(tool_name: str, tool_input: dict[str, Any]) -> None:
    approver = Approver(True)
    result = _handle(approver, tool_name, tool_input)
    assert isinstance(result, PermissionResultDeny)
    assert approver.calls == []
    assert _verdict(_hook(tool_name, tool_input)) == "deny"


@pytest.mark.parametrize("command", [
    "git push",
    "git push origin main",
    "git commit -m x && git push",
    "git -C . push --force",
])
def test_push_is_blocked_even_with_approval(command: str) -> None:
    approver = Approver(True)
    result = _handle(approver, "Bash", {"command": command})
    assert isinstance(result, PermissionResultDeny)
    assert approver.calls == []


# --- other zones ------------------------------------------------------------------


def test_reads_inside_the_repo_are_automatic_and_silent() -> None:
    approver = Approver(False)
    notices: list[Decision] = []
    result = _handle(approver, "Read", {"file_path": "jarvis/agent.py"}, allow_write=False, notices=notices)
    assert isinstance(result, PermissionResultAllow)
    assert approver.calls == []
    assert _hook("Read", {"file_path": "jarvis/agent.py"}, allow_write=False) == {}


@pytest.mark.parametrize("file_path", ["../outside.md", "C:/Windows/System32/drivers/etc/hosts"])
def test_outside_the_repo_is_blocked_for_reads_and_writes(file_path: str) -> None:
    for tool_name in ("Read", "Write"):
        approver = Approver(True)
        result = _handle(approver, tool_name, {"file_path": file_path, "content": "x"})
        assert isinstance(result, PermissionResultDeny)
        assert approver.calls == []


def test_read_only_mode_blocks_writes_and_commands() -> None:
    approver = Approver(True)
    for tool_name, tool_input in (
        ("Write", {"file_path": "tasks/a.md", "content": "x"}),
        ("Bash", {"command": "pytest"}),
    ):
        result = _handle(approver, tool_name, tool_input, allow_write=False)
        assert isinstance(result, PermissionResultDeny)
    assert approver.calls == []


def test_every_command_needs_approval() -> None:
    approver = Approver(True)
    result = _handle(approver, "Bash", {"command": "pytest -q"})
    assert isinstance(result, PermissionResultAllow)
    assert approver.calls[0].category == "testy"


def test_hook_asks_for_writes_and_commands() -> None:
    assert _verdict(_hook("Write", {"file_path": "tasks/a.md", "content": "x"})) == "ask"
    assert _verdict(_hook("Edit", {"file_path": "jarvis/cli.py"})) == "ask"
    assert _verdict(_hook("Bash", {"command": "pytest"})) == "ask"


def test_rejection_is_announced_to_the_user(capsys: pytest.CaptureFixture[str]) -> None:
    _handle(Approver(False), "Write", {"file_path": "README.md", "content": "x"})
    assert "Odrzucono — Friday nie wykona tej akcji." in capsys.readouterr().out


def test_ask_in_terminal_explains_the_change(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    decision = Decision(
        Status.NEEDS_APPROVAL, "Edytuj plik", "jarvis/cli.py",
        "plik poza tasks/ i notes/ (kod, konfiguracja lub dokumentacja)", "Edit",
        {"file_path": "jarvis/cli.py", "old_string": "stare", "new_string": "nowe"},
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": "t")
    assert agent.ask_in_terminal(decision) is True
    output = capsys.readouterr().out
    assert "Co: Edytuj plik\nPlik: jarvis/cli.py\nDlaczego: plik poza tasks/ i notes/" in output
    assert "Status: wymaga zatwierdzenia" in output
    assert "stare" in output and "nowe" in output


def test_ask_in_terminal_defaults_to_no(monkeypatch: pytest.MonkeyPatch) -> None:
    decision = Decision(Status.NEEDS_APPROVAL, "Uruchom polecenie (testy)", "pytest", "x", "Bash")
    monkeypatch.setattr("builtins.input", lambda _prompt="": "")
    assert agent.ask_in_terminal(decision) is False


def test_session_write_outside_tasks_asks_before_writing(
    monkeypatch: pytest.MonkeyPatch, task: Path
) -> None:
    results: list[Any] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        # Simulate Friday trying to change source code during the session.
        results.append(await options.can_use_tool(
            "Write", {"file_path": "jarvis/new.py", "content": "x"}, ToolPermissionContext()
        ))
        yield _result("done")

    monkeypatch.setattr(agent, "query", fake_query)
    approver = Approver(False)
    assert run_friday(str(task), allow_write=True, approve=approver) == "done"
    assert len(approver.calls) == 1
    assert isinstance(results[0], PermissionResultDeny)


def _structured_result(data: Any) -> ResultMessage:
    """Build a successful ResultMessage carrying structured output."""
    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id="test-session",
        structured_output=data,
    )


def _mock_structured_query(
    monkeypatch: pytest.MonkeyPatch, data: Any
) -> list[dict[str, Any]]:
    """Replace query() with a fake returning structured output; record its arguments."""
    calls: list[dict[str, Any]] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        calls.append({"prompt": prompt, "options": options})
        yield _structured_result(data)

    monkeypatch.setattr(agent, "query", fake_query)
    return calls


def test_draft_task_returns_title_and_body(
    monkeypatch: pytest.MonkeyPatch, task: Path
) -> None:
    _mock_structured_query(monkeypatch, {"title": " Zasady projektu ", "body": " Zrób to. "})
    assert draft_task("Podsumuj CLAUDE.md") == TaskDraft(title="Zasady projektu", body="Zrób to.")


def test_draft_task_is_read_only_with_structured_output(
    monkeypatch: pytest.MonkeyPatch, task: Path
) -> None:
    calls = _mock_structured_query(monkeypatch, {"title": "T", "body": "B"})
    draft_task("Podsumuj CLAUDE.md")
    options = calls[0]["options"]
    assert options.tools == ["Read", "Glob", "Grep"]
    assert options.allowed_tools == []
    assert "PreToolUse" in options.hooks
    assert options.output_format == {
        "type": "json_schema",
        "schema": agent.TASK_DRAFT_SCHEMA,
    }
    assert "Podsumuj CLAUDE.md" in calls[0]["prompt"]
    assert "Do not perform the task" in calls[0]["prompt"]


@pytest.mark.parametrize("description", ["", "   "])
def test_draft_task_rejects_empty_description(
    monkeypatch: pytest.MonkeyPatch, task: Path, description: str
) -> None:
    calls = _mock_structured_query(monkeypatch, {"title": "T", "body": "B"})
    with pytest.raises(ValueError, match="empty"):
        draft_task(description)
    assert calls == []


@pytest.mark.parametrize("data", [
    None,
    "not a dict",
    {"title": "T"},
    {"title": "", "body": "B"},
    {"title": "T", "body": "   "},
])
def test_draft_task_rejects_incomplete_draft(
    monkeypatch: pytest.MonkeyPatch, task: Path, data: Any
) -> None:
    _mock_structured_query(monkeypatch, data)
    with pytest.raises(RuntimeError, match="task draft"):
        draft_task("Podsumuj CLAUDE.md")


def test_draft_task_rejects_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_structured_query(monkeypatch, {"title": "T", "body": "B"})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-for-test")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        draft_task("Podsumuj CLAUDE.md")
    assert calls == []


@pytest.fixture
def received(monkeypatch: pytest.MonkeyPatch) -> list[events.Event]:
    """Collect every event emitted during a test."""
    collected: list[events.Event] = []
    monkeypatch.setattr(events, "_listeners", [collected.append])
    return collected


def test_final_result_emits_start_tool_and_finish(
    monkeypatch: pytest.MonkeyPatch, received: list[events.Event]
) -> None:
    result = ResultMessage(
        subtype="success",
        duration_ms=2500,
        duration_api_ms=2000,
        is_error=False,
        num_turns=3,
        session_id="test-session",
        result="ok",
        usage={"input_tokens": 120, "output_tokens": 45, "cache_read_input_tokens": 9000},
    )

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        yield AssistantMessage(
            content=[ToolUseBlock(id="t1", name="WebSearch", input={"query": "AI news"})],
            model="test-model",
        )
        yield result

    monkeypatch.setattr(agent, "query", fake_query)
    assert asyncio.run(agent.final_result("p", None, "research")) is result  # type: ignore[arg-type]
    assert [event.kind for event in received] == [
        events.AGENT_STARTED,
        events.AGENT_TOOL,
        events.AGENT_FINISHED,
    ]
    assert received[0].text == "Research szuka"
    assert received[1].text == "Research: WebSearch AI news"
    assert received[1].data == {"tool": "WebSearch", "target": "AI news"}
    finished = received[2]
    assert finished.data["input_tokens"] == 120
    assert finished.data["cache_creation_input_tokens"] == 0
    assert finished.data["num_turns"] == 3
    assert finished.text == (
        "Research — gotowe: wejście 120 (cache: odczyt 9000, zapis 0), "
        "wyjście 45 tokenów; tury: 3; 2.5 s"
    )


def test_final_result_emits_failure_and_reraises(
    monkeypatch: pytest.MonkeyPatch, received: list[events.Event]
) -> None:
    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        yield ResultMessage(
            subtype="error_max_turns",
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="test-session",
        )

    monkeypatch.setattr(agent, "query", fake_query)
    with pytest.raises(RuntimeError, match="error_max_turns"):
        asyncio.run(agent.final_result("p", None, "friday"))  # type: ignore[arg-type]
    assert [event.kind for event in received] == [events.AGENT_STARTED, events.AGENT_FAILED]
    assert received[1].text.startswith("Friday: błąd (")


def test_run_friday_reports_events_as_friday(
    task: Path, captured: list[dict[str, Any]], received: list[events.Event]
) -> None:
    run_friday(str(task))
    assert {event.agent for event in received} == {"friday"}
    assert received[-1].kind == events.AGENT_FINISHED


def test_tool_target_shortens_long_values() -> None:
    target = agent._tool_target({"command": "echo " + "x" * 200})
    assert len(target) == agent.TOOL_TARGET_CHARS
    assert target.endswith("…")
    assert agent._tool_target({"other": "value"}) == ""


def test_jarvis_profile_hook_and_handler(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    profile = permissions.jarvis_profile(agent.REPO_ROOT, tmp_path / "vault", True, ("mcp__jarvis__run_friday",))
    hook = make_policy_hook(True, notify=lambda decision: None, profile=profile)
    hook_result = asyncio.run(hook({"tool_name": "mcp__jarvis__run_friday", "tool_input": {}}, None, None))
    assert hook_result == {}
    code_edit = asyncio.run(hook({"tool_name": "Edit", "tool_input": {"file_path": "jarvis/cli.py"}}, None, None))
    assert code_edit["hookSpecificOutput"]["permissionDecision"] == "ask"
    approver = Approver(False)
    handler = make_permission_handler(approver, notify=lambda decision: None, profile=profile)
    result = asyncio.run(handler("Edit", {"file_path": "jarvis/cli.py"}, ToolPermissionContext()))
    assert isinstance(result, PermissionResultDeny)
    assert approver.calls[0].agent_genitive == "Jarvisa"
    assert "Odrzucono — Jarvis nie wykona tej akcji." in capsys.readouterr().out
    allowed = asyncio.run(handler("mcp__jarvis__run_friday", {"task_title": "x"}, ToolPermissionContext()))
    assert isinstance(allowed, PermissionResultAllow)


def test_print_notice_skips_own_tools(capsys: pytest.CaptureFixture[str]) -> None:
    tool_name = "mcp__jarvis__run_research"
    agent.print_notice(Decision(Status.AUTOMATIC, "Użyj narzędzia", tool_name, "własne narzędzie", tool_name))
    assert capsys.readouterr().out == ""
