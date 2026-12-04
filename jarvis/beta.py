"""Jarvis (beta): one conversation with Jarvis, who delegates work to Friday and Research.

Jarvis runs in one persistent SDK session (ClaudeSDKClient), so it remembers
the conversation. It has its own file tools and Bash under Jarvis's permission
profile (see jarvis.permissions.jarvis_profile) and the MCP tools from
jarvis.tools. This module does not import jarvis.cli; the menu passes in the
functions for questions and the daily note.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    ResultMessage,
    TextBlock,
)

from jarvis import agent, events, obsidian, permissions, tools
from jarvis.events import Event
from jarvis.permissions import Decision

AGENT_ID = "jarvis"
RULES_FILE = agent.REPO_ROOT / "JARVIS_RULES.md"
JARVIS_TOOLS = ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]
MCP_TOOL_TIMEOUT_MS = 30 * 60 * 1000
SESSION_ENV = {"MCP_TOOL_TIMEOUT": str(MCP_TOOL_TIMEOUT_MS), "ENABLE_TOOL_SEARCH": "false"}
EXIT_WORDS = ("exit", "koniec")
END_DAY_COMMAND = "/end-day"
PROMPT = "Jarvis> "
LOG_PREVIEW_CHARS = 300
JARVIS_PROMPT = (
    "You are Jarvis, the user's personal AI assistant and coordinator. Answer in Polish, briefly. "
    "Delegate: code analysis, code changes and larger edits -> run_friday on a task saved in "
    "tasks/ (write=true only if the task needs changes); new work for Friday -> draft_task first "
    "(the user decides whether to save it); never start a task the user did not ask for; "
    "questions that need the web -> run_research. Use Read/Glob/Grep for quick look-ups and "
    "Write/Edit/Bash only for small changes; they follow the permission policy. Call tools one "
    "at a time. If an action is rejected or blocked, do not retry it and tell the user."
)

ApproveCallback = Callable[[Decision], bool]
NotifyCallback = Callable[[Decision], None]
LogCallback = Callable[..., None]


def vault_or_none() -> Path | None:
    """Return the Obsidian vault root, or None if OBSIDIAN_VAULT_PATH is not usable."""
    try:
        return obsidian.get_vault_path()
    except obsidian.VaultConfigError:
        return None


def build_prompt(vault: Path | None) -> str:
    """Return Jarvis's system prompt: role, where the vault folder is, and JARVIS_RULES.md.

    Args:
        vault: The Obsidian vault root, or None if there is no vault.
    """
    if vault is None:
        place = "There is no Obsidian vault in this session; work in the repository only."
    else:
        folder = vault / permissions.VAULT_JARVIS_FOLDER
        place = f"Your Obsidian folder is {folder}; the rest of the vault is private."
    rules = RULES_FILE.read_text(encoding="utf-8").strip()
    return f"{JARVIS_PROMPT}\n\n{place}\n\nRules (JARVIS_RULES.md):\n\n{rules}"


def build_options(auto_writes: bool, approve: ApproveCallback, notify: NotifyCallback) -> ClaudeAgentOptions:
    """Build the SDK options for one Jarvis session.

    No settings files are loaded, so nothing is pre-allowed; only Jarvis's MCP
    tools are approved up front. Every other call passes the policy hook and
    the permission handler with Jarvis's profile.

    Args:
        auto_writes: Whether the user enabled automatic writes for this session.
        approve: Function asked to approve calls that need approval.
        notify: Function told about automatic writes, blocks and rejections.

    Returns:
        Configured ClaudeAgentOptions.
    """
    vault = vault_or_none()
    profile = permissions.jarvis_profile(agent.REPO_ROOT, vault, auto_writes, tools.QUALIFIED_TOOL_NAMES)
    return ClaudeAgentOptions(
        cwd=agent.REPO_ROOT,
        setting_sources=[],
        system_prompt=build_prompt(vault),
        tools=list(JARVIS_TOOLS),
        mcp_servers={tools.SERVER_NAME: tools.create_server()},
        allowed_tools=list(tools.QUALIFIED_TOOL_NAMES),
        permission_mode="default",
        can_use_tool=agent.make_permission_handler(approve, notify=notify, profile=profile),
        hooks={
            "PreToolUse": [
                HookMatcher(
                    matcher=None,
                    hooks=[agent.make_policy_hook(True, notify, profile=profile)],
                    on_failure="block",
                )
            ]
        },
        env=dict(SESSION_ENV),
    )


async def _turn(client: ClaudeSDKClient, text: str) -> str:
    """Send one message to Jarvis, print its reply and emit progress events.

    Args:
        client: A connected SDK client.
        text: The user's message.

    Returns:
        Jarvis's reply text.

    Raises:
        RuntimeError: If the turn ends with an error.
    """
    events.emit(Event(events.AGENT_STARTED, AGENT_ID, events.started_text(AGENT_ID)))
    replies: list[str] = []
    try:
        await client.query(text)
        async for message in client.receive_response():
            agent.emit_tool_events(AGENT_ID, message)
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock) and block.text.strip():
                        print()
                        print(f"Jarvis: {block.text.strip()}")
                        replies.append(block.text.strip())
            elif isinstance(message, ResultMessage):
                if message.is_error:
                    raise RuntimeError(f"Jarvis finished the turn with an error: {message.subtype}")
                agent.emit_finished(AGENT_ID, message)
    except Exception as error:
        events.emit(Event(events.AGENT_FAILED, AGENT_ID, f"Jarvis: błąd ({error})"))
        raise
    return "\n\n".join(replies)


def _preview(text: str) -> str:
    """Return a one-line preview of a reply for the daily note."""
    line = " ".join(text.split())
    if len(line) > LOG_PREVIEW_CHARS:
        return line[: LOG_PREVIEW_CHARS - 1] + "…"
    return line


async def converse(options: ClaudeAgentOptions, log: LogCallback, end_day: Callable[[], None]) -> None:
    """Talk with Jarvis until the user types "exit" or "koniec".

    "/end-day" writes the day summary. The user's messages and Jarvis's
    replies go to the daily note; a failed turn is reported and the
    conversation continues.

    Args:
        options: SDK options from build_options.
        log: Function adding an entry to the daily note: log(kind, text, details=None).
        end_day: Function writing the day summary (blocking; run in a thread).
    """
    async with ClaudeSDKClient(options=options) as client:
        while True:
            text = (await asyncio.to_thread(input, PROMPT)).strip()
            if text.lower() in EXIT_WORDS:
                print("Back to menu.")
                log("rozmowa", "Koniec rozmowy z Jarvisem (beta)")
                return
            if not text:
                continue
            if text.lower() == END_DAY_COMMAND:
                await asyncio.to_thread(end_day)
                continue
            log("rozmowa", f"Użytkownik: {text}")
            try:
                reply = await _turn(client, text)
            # A failed turn must not end the conversation.
            except Exception as error:  # noqa: BLE001
                print(f"Error: Jarvis failed ({error})")
                log("rozmowa", f"Błąd Jarvisa: {error}")
                continue
            if reply:
                log("rozmowa", f"Jarvis: {_preview(reply)}", details=reply if len(reply) > LOG_PREVIEW_CHARS else None)


def run(
    auto_writes: bool,
    approve: ApproveCallback,
    notify: NotifyCallback,
    log: LogCallback,
    end_day: Callable[[], None],
) -> None:
    """Run one Jarvis (beta) conversation in a single event loop.

    Args:
        auto_writes: Whether the user enabled automatic writes for this session.
        approve: Function asked to approve calls that need approval.
        notify: Function told about automatic writes, blocks and rejections.
        log: Function adding an entry to the daily note.
        end_day: Function writing the day summary.
    """
    asyncio.run(converse(build_options(auto_writes, approve, notify), log, end_day))
