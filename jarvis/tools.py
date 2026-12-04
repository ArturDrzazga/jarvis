"""Jarvis's own tools (an in-process MCP server): delegate work to Friday and Research.

Every tool is a thin wrapper over the menu logic in jarvis.cli, so the same
questions, permission policy, Obsidian reports and daily-note entries apply.
Each agent keeps its own ClaudeAgentOptions; the blocking agent calls run in a
worker thread, because the SDK calls these handlers inside a running event loop.
"""

import asyncio
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool

from jarvis import cli, tasks

SERVER_NAME = "jarvis"
TOOL_NAMES = ("draft_task", "run_friday", "run_research")
QUALIFIED_TOOL_NAMES = tuple(f"mcp__{SERVER_NAME}__{name}" for name in TOOL_NAMES)
MAX_REPORT_CHARS = 8000
MAX_LISTED_TASKS = 20

RUN_FRIDAY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "task_title": {"type": "string", "description": "Tytuł zadania zapisanego w tasks/."},
        "write": {
            "type": "boolean",
            "description": "Czy Friday ma mieć tryb zapisu; użytkownik i tak zatwierdza to t/n.",
        },
    },
    "required": ["task_title"],
}


def _text(text: str, is_error: bool = False) -> dict[str, Any]:
    """Build an MCP tool result with one text block."""
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["is_error"] = True
    return result


def shorten_report(report: str, path: str | None) -> str:
    """Limit Friday's report to MAX_REPORT_CHARS for Jarvis, saying where the full one is.

    Without an Obsidian copy the full report is printed in the terminal, so it is never lost.

    Args:
        report: Friday's full report.
        path: Path of the report's Obsidian copy, or None if it was not saved.

    Returns:
        The report itself, or its beginning with a note on where the rest is.
    """
    if len(report) <= MAX_REPORT_CHARS:
        return report
    if path is None:
        print()
        print("=== Friday's report (full) ===")
        print(report)
        where = "pełny raport wypisany w terminalu"
    else:
        where = f"pełny raport: {path}"
    cut = len(report) - MAX_REPORT_CHARS
    return f"{report[:MAX_REPORT_CHARS]}\n\n[… przycięto {cut} znaków; {where}]"


@tool(
    "draft_task",
    "Przygotuj z jednego zdania szkic zadania dla Fridaya. Użytkownik widzi szkic i decyduje "
    "(t/n), czy go zapisać w tasks/. Narzędzie nie uruchamia zadania.",
    {"description": str},
)
async def draft_task(args: dict[str, Any]) -> dict[str, Any]:
    """Draft a task with Friday and save it only after the user's "t"."""
    description = str(args.get("description", "")).strip()
    if not description:
        return _text("Opis zadania jest pusty.", is_error=True)
    title = await asyncio.to_thread(cli.draft_and_save, description)
    if title is None:
        return _text(
            "Zadanie nie zostało zapisane (użytkownik odmówił albo wystąpił błąd; szczegóły w terminalu)."
        )
    return _text(f"Zapisano zadanie „{title}” w tasks/. Nie uruchamiaj go bez prośby użytkownika.")


@tool(
    "run_friday",
    "Uruchom Fridaya (agent programistyczny) na zadaniu zapisanym w tasks/ i zwróć jego raport. "
    "Bez write Friday tylko czyta. Z write=true użytkownik najpierw zatwierdza tryb zapisu (t/n); "
    "potem obowiązuje polityka uprawnień Fridaya.",
    RUN_FRIDAY_SCHEMA,
)
async def run_friday(args: dict[str, Any]) -> dict[str, Any]:
    """Run Friday on a saved task; write mode only after the user's "t"."""
    title = str(args.get("task_title", "")).strip()
    titles = tasks.list_tasks(cli.TASKS_FOLDER)
    if title not in titles:
        listed = ", ".join(titles[:MAX_LISTED_TASKS]) or "(brak zadań)"
        return _text(f"Nie ma zadania „{title}”. Dostępne zadania: {listed}", is_error=True)
    allow_write = False
    if args.get("write"):
        allow_write = await asyncio.to_thread(cli.ask_friday_write, title)
    try:
        report, path = await asyncio.to_thread(cli.friday_on_task, title, allow_write)
    # Any failure of Friday's session goes back to Jarvis as an error result.
    except Exception as error:  # noqa: BLE001
        return _text(f"Friday zakończył pracę błędem: {error}", is_error=True)
    mode = "tryb zapisu" if allow_write else "tylko odczyt"
    return _text(f"Raport Fridaya ({mode}):\n\n{shorten_report(report, path)}")


@tool(
    "run_research",
    "Zbadaj temat w internecie (agent Research: WebSearch i WebFetch). Zwraca digest: odpowiedź, "
    "kluczowe fakty, źródła i pewność; pełny raport trafia do Obsidiana.",
    {"query": str},
)
async def run_research(args: dict[str, Any]) -> dict[str, Any]:
    """Run web research, save the full report and return the digest."""
    query = str(args.get("query", "")).strip()
    if not query:
        return _text("Zapytanie jest puste.", is_error=True)
    try:
        result, path = await asyncio.to_thread(cli.research_and_save, query)
    # Any failure of the research session goes back to Jarvis as an error result.
    except Exception as error:  # noqa: BLE001
        return _text(f"Research zakończył się błędem: {error}", is_error=True)
    return _text(f"{result.digest()}\n\nPełny raport: {path or 'niezapisany w Obsidianie'}")


def create_server() -> McpSdkServerConfig:
    """Create the in-process MCP server with Jarvis's tools (for ClaudeAgentOptions.mcp_servers)."""
    return create_sdk_mcp_server(SERVER_NAME, tools=[draft_task, run_friday, run_research])
