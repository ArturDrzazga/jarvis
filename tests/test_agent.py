"""Tests for the jarvis.agent module (no real Friday sessions)."""

import asyncio
import inspect
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolPermissionContext,
)

from jarvis import agent
from jarvis.agent import (
    TaskDraft,
    draft_task,
    make_permission_handler,
    resolve_writable_path,
    run_friday,
)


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
    """Fake approval function that records calls and returns a fixed answer."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, tool_name: str, tool_input: dict[str, Any]) -> bool:
        self.calls.append((tool_name, tool_input))
        return self.answer


def _decide(approver: Approver, tool_name: str, tool_input: dict[str, Any]) -> Any:
    """Run the permission handler once and return its decision."""
    handler = make_permission_handler(approver)
    return asyncio.run(handler(tool_name, tool_input, ToolPermissionContext()))


def test_run_friday_signature() -> None:
    signature = inspect.signature(run_friday)
    assert list(signature.parameters) == ["task_path", "allow_write", "approve"]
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
    assert "Write" not in options.allowed_tools
    assert "Edit" not in options.allowed_tools
    assert options.can_use_tool is None


def test_run_friday_with_write_has_write_and_edit(
    task: Path, captured: list[dict[str, Any]]
) -> None:
    run_friday(str(task), allow_write=True, approve=Approver(False))
    options = captured[0]["options"]
    assert "Write" in options.tools
    assert "Edit" in options.tools
    # Writes must never be auto-allowed; they go through the permission handler.
    assert "Write" not in options.allowed_tools
    assert "Edit" not in options.allowed_tools
    assert options.can_use_tool is not None
    assert options.permission_mode == "default"
    assert "tasks/, notes/" in captured[0]["prompt"]


def test_write_in_allowed_dir_needs_approval_and_is_denied_when_rejected() -> None:
    approver = Approver(False)
    tool_input = {"file_path": "tasks/plan.md", "content": "x"}
    decision = _decide(approver, "Write", tool_input)
    assert isinstance(decision, PermissionResultDeny)
    assert approver.calls == [("Write", tool_input)]


def test_write_in_allowed_dir_is_allowed_after_approval() -> None:
    approver = Approver(True)
    decision = _decide(approver, "Edit", {
        "file_path": str(agent.REPO_ROOT / "notes" / "idea.md"),
        "old_string": "a",
        "new_string": "b",
    })
    assert isinstance(decision, PermissionResultAllow)
    assert len(approver.calls) == 1


@pytest.mark.parametrize("file_path", [
    "jarvis/agent.py",
    ".env",
    "tasks",
    "tasks/../jarvis/cli.py",
    "../outside.md",
    "C:/Windows/System32/drivers/etc/hosts",
    "",
])
def test_write_outside_allowed_dirs_is_denied_without_asking(file_path: str) -> None:
    approver = Approver(True)
    decision = _decide(approver, "Write", {"file_path": file_path, "content": "x"})
    assert isinstance(decision, PermissionResultDeny)
    assert approver.calls == []


def test_read_tools_are_allowed_without_asking() -> None:
    approver = Approver(False)
    decision = _decide(approver, "Read", {"file_path": "jarvis/agent.py"})
    assert isinstance(decision, PermissionResultAllow)
    assert approver.calls == []


def test_other_tools_are_denied() -> None:
    approver = Approver(True)
    decision = _decide(approver, "Bash", {"command": "echo hi"})
    assert isinstance(decision, PermissionResultDeny)
    assert approver.calls == []


def test_resolve_writable_path_accepts_nested_file() -> None:
    path = resolve_writable_path("notes/sub/idea.md")
    assert path == (agent.REPO_ROOT / "notes" / "sub" / "idea.md").resolve()


def test_session_write_attempt_asks_before_writing(
    monkeypatch: pytest.MonkeyPatch, task: Path
) -> None:
    decisions: list[Any] = []

    async def fake_query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        # Simulate Friday trying to write a file during the session.
        decision = await options.can_use_tool(
            "Write", {"file_path": "tasks/new.md", "content": "x"}, ToolPermissionContext()
        )
        decisions.append(decision)
        yield _result("done")

    monkeypatch.setattr(agent, "query", fake_query)
    approver = Approver(False)
    assert run_friday(str(task), allow_write=True, approve=approver) == "done"
    assert len(approver.calls) == 1
    assert isinstance(decisions[0], PermissionResultDeny)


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
    assert options.can_use_tool is None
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
