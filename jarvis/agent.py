"""Run the Friday coding agent through the Claude Agent SDK."""

import asyncio
import os
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

REPO_ROOT = Path(__file__).resolve().parent.parent
FRIDAY_DEFINITION = REPO_ROOT / ".claude" / "agents" / "friday.md"
READ_ONLY_TOOLS = ["Read", "Glob", "Grep"]
MAX_TURNS = 20
API_KEY_VARIABLES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def _load_friday_prompt() -> str:
    """Return the body of Friday's subagent definition without its frontmatter."""
    text = FRIDAY_DEFINITION.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, _, body = text.split("---", 2)
        return body.strip()
    return text.strip()


def _ensure_subscription_auth() -> None:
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


async def _run(prompt: str) -> str:
    """Run one Friday session and return its final report."""
    options = ClaudeAgentOptions(
        cwd=REPO_ROOT,
        setting_sources=["project"],
        system_prompt={
            "type": "preset",
            "preset": "claude_code",
            "append": _load_friday_prompt(),
        },
        tools=READ_ONLY_TOOLS,
        allowed_tools=READ_ONLY_TOOLS,
        max_turns=MAX_TURNS,
    )
    report: str | None = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            if message.is_error:
                raise RuntimeError(f"Friday finished with an error: {message.subtype}")
            report = message.result
    if report is None:
        raise RuntimeError("Friday finished without a report.")
    return report


def run_friday(task_path: str) -> str:
    """Ask Friday to work on a task file and return its report.

    Friday runs with read-only tools: it reads the task and the repository,
    then reports a plan, findings and open questions. It does not change files.
    Authentication uses the existing Claude Code login (claude.ai subscription).

    Args:
        task_path: Path to a Markdown task file.

    Returns:
        Friday's final report as text.

    Raises:
        FileNotFoundError: If the task file does not exist.
        RuntimeError: If an API key is set, or the session ends with an error.
    """
    path = Path(task_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Task file not found: {path}")
    _ensure_subscription_auth()
    prompt = (
        f"Read the task file at {path} and work on it. "
        "Report what you found, your proposed plan, and any questions."
    )
    return asyncio.run(_run(prompt))
