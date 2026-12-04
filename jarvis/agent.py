"""Run the Friday coding agent through the Claude Agent SDK."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolPermissionContext,
    ToolUseBlock,
    query,
)

from jarvis import events, permissions
from jarvis.events import Event
from jarvis.permissions import Decision, Profile, Status

REPO_ROOT = Path(__file__).resolve().parent.parent
FRIDAY_DEFINITION = REPO_ROOT / ".claude" / "agents" / "friday.md"
READ_ONLY_TOOLS = list(permissions.READ_TOOLS)
WRITE_MODE_TOOLS = READ_ONLY_TOOLS + list(permissions.WRITE_TOOLS) + [permissions.COMMAND_TOOL]
MAX_TURNS = 20
API_KEY_VARIABLES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
PREVIEW_CHARS = 2000
TOOL_TARGET_KEYS = ("file_path", "pattern", "command", "query", "url")
TOOL_TARGET_CHARS = 80
USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)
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
ApprovalCallback = Callable[[Decision], bool]
NotifyCallback = Callable[[Decision], None]
PermissionHandler = Callable[
    [str, dict[str, Any], ToolPermissionContext], Awaitable[PermissionResult]
]
HookCallback = Callable[[Any, str | None, Any], Awaitable[dict[str, Any]]]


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


def _print_preview(label: str, text: str) -> None:
    """Print a labelled, length-limited preview of text."""
    print(f"--- {label} ---")
    print(text[:PREVIEW_CHARS])
    if len(text) > PREVIEW_CHARS:
        print(f"... ({len(text) - PREVIEW_CHARS} more characters)")


def ask_in_terminal(decision: Decision) -> bool:
    """Explain a change or command that needs approval and ask the user.

    Shows what Friday wants to do, on which file or with which command, why
    approval is needed, Friday's own description if available, and a preview
    of the change.

    Args:
        decision: The policy decision for the tool call (status NEEDS_APPROVAL).

    Returns:
        True if the user approved, False otherwise (the default).
    """
    print()
    print(decision.message())
    tool_input = decision.tool_input
    if decision.tool_name == "Write":
        _print_preview("Treść", str(tool_input.get("content", "")))
    elif decision.tool_name == "Edit":
        if tool_input.get("replace_all"):
            print("(zamiana wszystkich wystąpień)")
        _print_preview("Zamień", str(tool_input.get("old_string", "")))
        _print_preview("Na", str(tool_input.get("new_string", "")))
    answer = input("Zatwierdzić? [t/N]: ").strip().lower()
    return answer in ("t", "tak", "y", "yes")


def _is_quiet(decision: Decision) -> bool:
    """Return True for automatic calls that are not announced: reads and the agent's own tools."""
    if decision.status is not Status.AUTOMATIC:
        return False
    return decision.tool_name in permissions.READ_TOOLS or decision.tool_name.startswith("mcp__")


def print_notice(decision: Decision) -> None:
    """Tell the user about an automatic write or a blocked action.

    Automatic reads and the agent's own tools are not reported, to keep the
    output readable (tool calls are visible as progress events).

    Args:
        decision: The policy decision for the tool call.
    """
    if _is_quiet(decision):
        return
    print()
    print(decision.message())


def _decide(
    tool_name: str, tool_input: dict[str, Any], profile: Profile, readable: frozenset[Path]
) -> Decision:
    """Apply the permission policy, letting Friday read its own task file wherever it is."""
    if tool_name == "Read":
        raw_path = str(tool_input.get("file_path", "") or "")
        if raw_path and Path(raw_path).resolve() in readable:
            return Decision(Status.AUTOMATIC, "Odczytaj plik", raw_path, "plik zadania", tool_name, tool_input)
    return permissions.decide_for(tool_name, tool_input, profile)


def make_permission_handler(
    approve: ApprovalCallback,
    allow_write: bool = True,
    notify: NotifyCallback = print_notice,
    readable: frozenset[Path] = frozenset(),
    profile: Profile | None = None,
) -> PermissionHandler:
    """Build the can_use_tool callback that applies an agent's permission policy.

    Automatic calls are allowed (writes are announced through ``notify``),
    blocked calls are denied and announced, and calls that need approval are
    allowed only if ``approve`` returns True. A rejection is announced to the
    user and explained to the agent, who must not retry it.

    Args:
        approve: Function asked to approve each call that needs approval.
        allow_write: Whether the user enabled write mode for this run
            (used only for Friday's default profile).
        notify: Function told about automatic writes, blocks and rejections.
        readable: Extra files Friday may read even outside the repository.
        profile: The agent's permission zones; defaults to Friday's.

    Returns:
        An async permission handler for ClaudeAgentOptions.can_use_tool.
    """
    lock = asyncio.Lock()
    zones = profile or permissions.friday_profile(REPO_ROOT, allow_write)

    async def handle(
        tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResult:
        decision = _decide(tool_name, tool_input, zones, readable)
        if decision.status is Status.AUTOMATIC:
            notify(decision)
            return PermissionResultAllow()
        if decision.status is Status.BLOCKED:
            notify(decision)
            return PermissionResultDeny(message=f"Zablokowane przez politykę uprawnień: {decision.reason}")
        # One question at a time, even if Friday requests several actions at once.
        async with lock:
            approved = await asyncio.to_thread(approve, decision)
        if not approved:
            print(f"Odrzucono — {zones.agent} nie wykona tej akcji.")
            return PermissionResultDeny(
                message="The user rejected this action. Do not retry it; mention it in your report."
            )
        return PermissionResultAllow()

    return handle


def make_policy_hook(
    allow_write: bool,
    notify: NotifyCallback = print_notice,
    readable: frozenset[Path] = frozenset(),
    profile: Profile | None = None,
) -> HookCallback:
    """Build the PreToolUse hook that enforces the policy on every tool call.

    Hooks run for every call, also for reads that Claude Code would allow
    without asking, so blocked zones (secrets, outside the repository) are
    denied here. Writes and commands are sent to the permission handler
    ("ask"), even if some settings file would allow them, so approval cannot
    be skipped.

    Reads and the agent's own (trusted) tools pass without "ask".

    Args:
        allow_write: Whether the user enabled write mode for this run
            (used only for Friday's default profile).
        notify: Function told about blocked calls.
        readable: Extra files Friday may read even outside the repository.
        profile: The agent's permission zones; defaults to Friday's.

    Returns:
        An async PreToolUse hook callback.
    """
    zones = profile or permissions.friday_profile(REPO_ROOT, allow_write)

    async def hook(input_data: Any, tool_use_id: str | None, context: Any) -> dict[str, Any]:
        tool_name = str(input_data.get("tool_name", ""))
        tool_input = input_data.get("tool_input") or {}
        decision = _decide(tool_name, tool_input, zones, readable)
        if decision.status is Status.BLOCKED:
            notify(decision)
            verdict, reason = "deny", f"Zablokowane przez politykę uprawnień: {decision.reason}"
        elif decision.status is Status.AUTOMATIC and (
            tool_name in permissions.READ_TOOLS or tool_name in zones.trusted_tools
        ):
            return {}
        else:
            verdict, reason = "ask", decision.reason
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": verdict,
                "permissionDecisionReason": reason,
            }
        }

    return hook


def _build_options(
    allow_write: bool,
    approve: ApprovalCallback,
    notify: NotifyCallback = print_notice,
    readable: frozenset[Path] = frozenset(),
) -> ClaudeAgentOptions:
    """Build the SDK options for one Friday session.

    Read-only mode offers only Read, Glob and Grep. Write mode adds Write, Edit
    and Bash. In both modes every call passes the policy hook and the
    permission handler (see jarvis.permissions); nothing is pre-allowed.

    Args:
        allow_write: Whether the user enabled write mode for this run.
        approve: Function asked to approve calls that need approval.
        notify: Function told about automatic writes, blocks and rejections.
        readable: Extra files Friday may read even outside the repository.

    Returns:
        Configured ClaudeAgentOptions.
    """
    return ClaudeAgentOptions(
        cwd=REPO_ROOT,
        setting_sources=["project"],
        system_prompt={
            "type": "preset",
            "preset": "claude_code",
            "append": _load_friday_prompt(),
        },
        tools=WRITE_MODE_TOOLS if allow_write else READ_ONLY_TOOLS,
        permission_mode="default",
        can_use_tool=make_permission_handler(approve, allow_write, notify, readable),
        hooks={
            "PreToolUse": [
                HookMatcher(
                    matcher=None,
                    hooks=[make_policy_hook(allow_write, notify, readable)],
                    on_failure="block",
                )
            ]
        },
        max_turns=MAX_TURNS,
    )


def _tool_target(tool_input: dict[str, Any]) -> str:
    """Return a short description of what a tool call works on (file, pattern, command, query)."""
    for key in TOOL_TARGET_KEYS:
        value = str(tool_input.get(key, "") or "").strip()
        if value:
            value = " ".join(value.split())
            if len(value) > TOOL_TARGET_CHARS:
                value = value[: TOOL_TARGET_CHARS - 1] + "…"
            return value
    return ""


def usage_data(result: ResultMessage) -> dict[str, int]:
    """Return token usage, turns and duration of a finished session; missing values are 0."""
    usage = result.usage or {}
    data = {key: int(usage.get(key) or 0) for key in USAGE_KEYS}
    data["num_turns"] = result.num_turns
    data["duration_ms"] = result.duration_ms
    return data


def describe_usage(result: ResultMessage) -> str:
    """Describe token usage of a finished session in one Polish line."""
    data = usage_data(result)
    return (
        f"wejście {data['input_tokens']} (cache: odczyt {data['cache_read_input_tokens']}, "
        f"zapis {data['cache_creation_input_tokens']}), wyjście {data['output_tokens']} tokenów; "
        f"tury: {data['num_turns']}; {data['duration_ms'] / 1000:.1f} s"
    )


def emit_tool_events(agent: str, message: Any) -> None:
    """Emit a progress event for every tool call in an assistant message.

    Args:
        agent: Agent id used in events, e.g. "friday" or "jarvis".
        message: Any message from an SDK session; only AssistantMessage is used.
    """
    if not isinstance(message, AssistantMessage):
        return
    name = events.label(agent)
    for block in message.content:
        if isinstance(block, ToolUseBlock):
            target = _tool_target(block.input)
            events.emit(
                Event(
                    events.AGENT_TOOL,
                    agent,
                    f"{name}: {block.name} {target}".rstrip(),
                    {"tool": block.name, "target": target},
                )
            )


def emit_finished(agent: str, result: ResultMessage) -> None:
    """Emit the end-of-session event with token usage.

    Args:
        agent: Agent id used in events.
        result: The session's (or turn's) result message.
    """
    events.emit(
        Event(
            events.AGENT_FINISHED,
            agent,
            f"{events.label(agent)} — gotowe: {describe_usage(result)}",
            usage_data(result),
        )
    )


async def final_result(
    prompt: str, options: ClaudeAgentOptions, agent: str = "friday"
) -> ResultMessage:
    """Run one agent session (Friday or another Jarvis agent) and return its result.

    Emits progress events (see jarvis.events): start, every tool call, and
    either the end with token usage or the failure.

    Args:
        prompt: The prompt for the agent.
        options: SDK options of the agent.
        agent: Agent id used in events, e.g. "friday" or "research".

    Raises:
        RuntimeError: If the session ends with an error or without a result.
    """
    events.emit(Event(events.AGENT_STARTED, agent, events.started_text(agent)))
    result: ResultMessage | None = None
    try:
        async for message in query(prompt=prompt, options=options):
            emit_tool_events(agent, message)
            if isinstance(message, ResultMessage):
                if message.is_error:
                    raise RuntimeError(f"Agent session finished with an error: {message.subtype}")
                result = message
        if result is None:
            raise RuntimeError("Agent session finished without a result.")
    except Exception as error:
        events.emit(Event(events.AGENT_FAILED, agent, f"{events.label(agent)}: błąd ({error})"))
        raise
    emit_finished(agent, result)
    return result


async def _run(prompt: str, options: ClaudeAgentOptions) -> str:
    """Run one Friday session and return its final report."""
    result = await final_result(prompt, options, "friday")
    if result.result is None:
        raise RuntimeError("Friday finished without a report.")
    return result.result


def run_friday(
    task_path: str,
    allow_write: bool = False,
    approve: ApprovalCallback | None = None,
    notify: NotifyCallback | None = None,
) -> str:
    """Ask Friday to work on a task file and return its report.

    By default Friday is read-only: it reads the task and the repository,
    then reports a plan, findings and open questions. With ``allow_write``
    the permission policy applies (see jarvis.permissions): writes in tasks/
    and notes/ are automatic, other files in the repository and every shell
    command need approval, and secrets, anything outside the repository and
    git push are always blocked. Authentication uses the existing Claude Code
    login (claude.ai subscription).

    Args:
        task_path: Path to a Markdown task file.
        allow_write: Enable write mode (Write, Edit and Bash under the policy).
        approve: Approval function; defaults to a terminal prompt.
        notify: Told about automatic writes, blocks and rejections;
            defaults to printing them.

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
        prompt += (
            " Write mode is on: you may create or edit files in tasks/ and notes/"
            " without asking. Changing any other file in the repository and every"
            " shell command need the user's approval; never git push. Never read or"
            " write secrets (.env, keys, tokens, passwords, .git/, .ssh/) or anything"
            " outside the repository. Before each change or command, say in one"
            " sentence why you need it. If an action is rejected or blocked, do not"
            " retry it and mention it in your report."
        )
    options = _build_options(
        allow_write, approve or ask_in_terminal, notify or print_notice, frozenset({path})
    )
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
    result = asyncio.run(final_result(prompt, options, "draft"))
    data = result.structured_output
    if not isinstance(data, dict):
        raise RuntimeError("Friday returned no task draft.")
    title = str(data.get("title", "")).strip()
    body = str(data.get("body", "")).strip()
    if not title or not body:
        raise RuntimeError("Friday returned an incomplete task draft.")
    return TaskDraft(title=title, body=body)
