"""Run the Friday coding agent through the Claude Agent SDK."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolPermissionContext,
    query,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FRIDAY_DEFINITION = REPO_ROOT / ".claude" / "agents" / "friday.md"
READ_ONLY_TOOLS = ["Read", "Glob", "Grep"]
WRITE_TOOLS = ["Write", "Edit"]
WRITABLE_DIRS = ("tasks", "notes")
MAX_TURNS = 20
API_KEY_VARIABLES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
PREVIEW_CHARS = 2000
TASK_DRAFT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "body": {"type": "string"},
    },
    "required": ["title", "body"],
    "additionalProperties": False,
}

PermissionResult = PermissionResultAllow | PermissionResultDeny
ApprovalCallback = Callable[[str, dict[str, Any]], bool]
PermissionHandler = Callable[
    [str, dict[str, Any], ToolPermissionContext], Awaitable[PermissionResult]
]


@dataclass(frozen=True)
class TaskDraft:
    """A task proposed by Friday: a short title and an instruction body."""

    title: str
    body: str


def _load_friday_prompt() -> str:
    """Return the body of Friday's subagent definition without its frontmatter."""
    text = FRIDAY_DEFINITION.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, _, body = text.split("---", 2)
        return body.strip()
    return text.strip()


def ensure_subscription_auth() -> None:
    """Refuse to run when an API credential would override the claude.ai login.

    Raises:
        RuntimeError: If an API key or token environment variable is set.
    """
    for name in API_KEY_VARIABLES:
        if os.environ.get(name):
            raise RuntimeError(
                f"{name} is set. Friday uses the claude.ai login only; "
                "unset the variable and try again."
            )


def resolve_writable_path(file_path: str) -> Path | None:
    """Return the resolved path if Friday may write it, otherwise None.

    Only files strictly inside one of WRITABLE_DIRS in the repository qualify.
    Relative paths are taken from the repository root; ``..`` and symlinks are
    resolved before the check, so they cannot escape the allowed folders.

    Args:
        file_path: Path requested by a Write or Edit tool call.

    Returns:
        The resolved absolute path, or None if writing there is not allowed.
    """
    if not file_path:
        return None
    path = Path(file_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    resolved = path.resolve()
    for name in WRITABLE_DIRS:
        root = (REPO_ROOT / name).resolve()
        if resolved != root and resolved.is_relative_to(root):
            return resolved
    return None


def _print_preview(label: str, text: str) -> None:
    """Print a labelled, length-limited preview of text."""
    print(f"--- {label} ---")
    print(text[:PREVIEW_CHARS])
    if len(text) > PREVIEW_CHARS:
        print(f"... ({len(text) - PREVIEW_CHARS} more characters)")


def ask_in_terminal(tool_name: str, tool_input: dict[str, Any]) -> bool:
    """Show a proposed file change and ask the user to approve it.

    Args:
        tool_name: Name of the tool Friday wants to use (Write or Edit).
        tool_input: Arguments of the tool call.

    Returns:
        True if the user approved the change, False otherwise (the default).
    """
    print()
    print(f"Friday wants to use {tool_name} on: {tool_input.get('file_path')}")
    if tool_name == "Write":
        _print_preview("Content", str(tool_input.get("content", "")))
    else:
        if tool_input.get("replace_all"):
            print("(replace all occurrences)")
        _print_preview("Replace", str(tool_input.get("old_string", "")))
        _print_preview("With", str(tool_input.get("new_string", "")))
    answer = input("Allow this change? [y/N]: ").strip().lower()
    return answer in ("y", "yes", "t", "tak")


def make_permission_handler(approve: ApprovalCallback) -> PermissionHandler:
    """Build the can_use_tool callback that guards Friday's tool calls.

    Read-only tools are allowed. Write and Edit are allowed only for paths
    inside WRITABLE_DIRS and only after ``approve`` returns True. Every other
    tool is denied.

    Args:
        approve: Function asked to approve each permitted write.

    Returns:
        An async permission handler for ClaudeAgentOptions.can_use_tool.
    """
    lock = asyncio.Lock()

    async def handle(
        tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResult:
        if tool_name in READ_ONLY_TOOLS:
            return PermissionResultAllow()
        if tool_name not in WRITE_TOOLS:
            return PermissionResultDeny(message=f"Tool {tool_name} is not available to Friday.")
        if resolve_writable_path(str(tool_input.get("file_path", ""))) is None:
            allowed = ", ".join(f"{name}/" for name in WRITABLE_DIRS)
            return PermissionResultDeny(message=f"Friday may only write inside: {allowed}")
        # One question at a time, even if Friday requests several writes at once.
        async with lock:
            approved = await asyncio.to_thread(approve, tool_name, tool_input)
        if not approved:
            return PermissionResultDeny(message="The user rejected this change.")
        return PermissionResultAllow()

    return handle


def _build_options(allow_write: bool, approve: ApprovalCallback) -> ClaudeAgentOptions:
    """Build the SDK options for one Friday session.

    Args:
        allow_write: Whether Write and Edit are available (each write still needs approval).
        approve: Function asked to approve each write when allow_write is True.

    Returns:
        Configured ClaudeAgentOptions.
    """
    system_prompt = {
        "type": "preset",
        "preset": "claude_code",
        "append": _load_friday_prompt(),
    }
    if not allow_write:
        return ClaudeAgentOptions(
            cwd=REPO_ROOT,
            setting_sources=["project"],
            system_prompt=system_prompt,
            tools=READ_ONLY_TOOLS,
            allowed_tools=READ_ONLY_TOOLS,
            max_turns=MAX_TURNS,
        )
    # No allowed_tools here: every call goes through the permission handler.
    return ClaudeAgentOptions(
        cwd=REPO_ROOT,
        setting_sources=["project"],
        system_prompt=system_prompt,
        tools=READ_ONLY_TOOLS + WRITE_TOOLS,
        permission_mode="default",
        can_use_tool=make_permission_handler(approve),
        max_turns=MAX_TURNS,
    )


async def final_result(prompt: str, options: ClaudeAgentOptions) -> ResultMessage:
    """Run one agent session (Friday or another Jarvis agent) and return its result.

    Raises:
        RuntimeError: If the session ends with an error or without a result.
    """
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            if message.is_error:
                raise RuntimeError(f"Agent session finished with an error: {message.subtype}")
            result = message
    if result is None:
        raise RuntimeError("Agent session finished without a result.")
    return result


async def _run(prompt: str, options: ClaudeAgentOptions) -> str:
    """Run one Friday session and return its final report."""
    result = await final_result(prompt, options)
    if result.result is None:
        raise RuntimeError("Friday finished without a report.")
    return result.result


def run_friday(
    task_path: str,
    allow_write: bool = False,
    approve: ApprovalCallback | None = None,
) -> str:
    """Ask Friday to work on a task file and return its report.

    By default Friday is read-only: it reads the task and the repository,
    then reports a plan, findings and open questions. With ``allow_write``
    it may also create or edit files inside WRITABLE_DIRS, and only after
    each change is approved. Authentication uses the existing Claude Code
    login (claude.ai subscription).

    Args:
        task_path: Path to a Markdown task file.
        allow_write: Enable Write and Edit, guarded by path checks and approval.
        approve: Approval function for writes; defaults to a terminal prompt.

    Returns:
        Friday's final report as text.

    Raises:
        FileNotFoundError: If the task file does not exist.
        RuntimeError: If an API key is set, or the session ends with an error.
    """
    path = Path(task_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Task file not found: {path}")
    ensure_subscription_auth()
    prompt = (
        f"Read the task file at {path} and work on it. "
        "Report what you found, your proposed plan, and any questions."
    )
    if allow_write:
        allowed = ", ".join(f"{name}/" for name in WRITABLE_DIRS)
        prompt += (
            f" You may create or edit files only inside {allowed} of the repository."
            " Each change needs the user's approval; if a change is rejected,"
            " do not retry it and mention it in your report."
        )
    options = _build_options(allow_write, approve or ask_in_terminal)
    return asyncio.run(_run(prompt, options))


def draft_task(description: str) -> TaskDraft:
    """Ask Friday to turn a one-line request into a task draft.

    Friday runs read-only (Read, Glob, Grep) and may read the repository to
    make the task precise, but it does not perform the task and writes
    nothing. Saving the draft is left to the caller. Authentication uses the
    existing Claude Code login (claude.ai subscription).

    Args:
        description: One-line description of what should be done.

    Returns:
        The proposed task title and body.

    Raises:
        ValueError: If the description is empty.
        RuntimeError: If an API key is set, the session ends with an error,
            or Friday returns an incomplete draft.
    """
    description = description.strip()
    if not description:
        raise ValueError("Task description is empty")
    ensure_subscription_auth()
    prompt = (
        "Turn the following one-line request into a task for Friday. "
        "Do not perform the task and do not change any files; you may read "
        "the repository to make the task precise. Return a short title "
        "(3-5 words, usable as a file name) and a body with a clear, "
        "self-contained instruction for Friday. Write both in Polish.\n\n"
        f"Request: {description}"
    )
    options = replace(
        _build_options(allow_write=False, approve=ask_in_terminal),
        output_format={"type": "json_schema", "schema": TASK_DRAFT_SCHEMA},
    )
    result = asyncio.run(final_result(prompt, options))
    data = result.structured_output
    if not isinstance(data, dict):
        raise RuntimeError("Friday returned no task draft.")
    title = str(data.get("title", "")).strip()
    body = str(data.get("body", "")).strip()
    if not title or not body:
        raise RuntimeError("Friday returned an incomplete task draft.")
    return TaskDraft(title=title, body=body)
